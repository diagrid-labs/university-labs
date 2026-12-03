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

    // IDs are lowercase letters, digits and dashes, at most 40 characters. matches() needs the
    // whole string to match; "$" would also accept a trailing newline.
    private static final Pattern ID_PATTERN = Pattern.compile("[a-z0-9-]{1,40}");

    // Thrown for input the HTTP contract refuses. ApiErrors turns it into a 400.
    static class InvalidInputException extends RuntimeException {
        final String code;

        InvalidInputException(String code) {
            this.code = code;
        }
    }

    // Both fields are required: null means the field was missing or not a string.
    record StartRequest(String repairId, String sensorId) {
    }

    private final JsonMapper jsonMapper;

    Validation(JsonMapper jsonMapper) {
        this.jsonMapper = jsonMapper;
    }

    // The body is read as a string and parsed here, not bound as a parameter: Spring would answer
    // a bad body with its own 400, and the contract has its own error code. Only a body sent as
    // JSON counts, as in the other languages. A body that can't be read is a request without IDs.
    StartRequest parse(String contentType, String body) {
        JsonNode root;
        try {
            root = jsonMapper.readTree(jsonBody(contentType, body));
        } catch (RuntimeException e) {
            return new StartRequest(null, null);
        }
        return new StartRequest(textOrNull(root.path("repairId")), textOrNull(root.path("sensorId")));
    }

    void requireValidId(String id) {
        if (id == null || !ID_PATTERN.matcher(id).matches()) {
            throw new InvalidInputException("INVALID_ID");
        }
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
