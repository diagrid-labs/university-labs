package io.diagrid.university.workflowsactors.engineering;

import java.util.regex.Pattern;
import org.springframework.http.InvalidMediaTypeException;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

// The input rules, the same in every language of the track.
@Component
class Validation {

    // Lowercase letters, digits and dashes, at most 40 characters. matches() needs the whole
    // string to match; "$" would also accept a trailing newline.
    private static final Pattern ID_PATTERN = Pattern.compile("[a-z0-9-]{1,40}");

    // A firmware version is two numbers with a dot, such as 2.4.
    private static final Pattern VERSION_PATTERN = Pattern.compile("[0-9]+\\.[0-9]+");

    static final String DEFAULT_VERSION = "2.4";

    // Thrown for input the HTTP contract refuses. ApiErrors turns it into a 400.
    static class InvalidInputException extends RuntimeException {
        final String code;

        InvalidInputException(String code) {
            this.code = code;
        }
    }

    // Both fields are optional: null means the field was missing. A body that can't be read gets
    // an empty version, so it ends as INVALID_VERSION.
    record StartRequest(String rolloutId, String version) {
    }

    private final JsonMapper jsonMapper;

    Validation(JsonMapper jsonMapper) {
        this.jsonMapper = jsonMapper;
    }

    // The body is read as a string and parsed here, not bound as a parameter: Spring would answer
    // a bad body with its own 400, and the contract has its own error codes. Only a body sent as
    // JSON counts, as in the other languages; no body, or {}, is a request without fields.
    StartRequest parse(String contentType, String body) {
        String json = jsonBody(contentType, body);
        if (json.isBlank()) {
            return new StartRequest(null, null);
        }
        StartRequest unreadable = new StartRequest(null, "");
        JsonNode root;
        try {
            root = jsonMapper.readTree(json);
        } catch (RuntimeException e) {
            return unreadable;
        }
        if (root.isNull()) {
            return new StartRequest(null, null);
        }
        if (!root.isObject()) {
            return unreadable;
        }
        JsonNode rolloutId = root.path("rolloutId");
        JsonNode version = root.path("version");
        if (!isStringOrAbsent(rolloutId) || !isStringOrAbsent(version)) {
            return unreadable;
        }
        return new StartRequest(textOrNull(rolloutId), textOrNull(version));
    }

    void requireValidId(String id) {
        if (!ID_PATTERN.matcher(id).matches()) {
            throw new InvalidInputException("INVALID_ID");
        }
    }

    void requireValidVersion(String version) {
        if (!VERSION_PATTERN.matcher(version).matches()) {
            throw new InvalidInputException("INVALID_VERSION");
        }
    }

    private static boolean isStringOrAbsent(JsonNode node) {
        return node.isMissingNode() || node.isNull() || node.isString();
    }

    private static String textOrNull(JsonNode node) {
        return node.isString() ? node.stringValue() : null;
    }

    private static String jsonBody(String contentType, String body) {
        if (contentType == null || body == null) {
            return "";
        }
        try {
            return MediaType.parseMediaType(contentType).equalsTypeAndSubtype(MediaType.APPLICATION_JSON)
                    ? body
                    : "";
        } catch (InvalidMediaTypeException e) {
            return "";
        }
    }
}
