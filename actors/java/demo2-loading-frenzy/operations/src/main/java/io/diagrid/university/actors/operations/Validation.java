package io.diagrid.university.actors.operations;

import java.util.regex.Pattern;
import org.springframework.http.InvalidMediaTypeException;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

// The input rules, the same in every language of the track. The controller checks them before
// it calls an actor.
@Component
class Validation {

    // CargoHoldActor checks the count against it too.
    static final int MAX_COUNT = 1000;

    // Hold IDs are lowercase letters, digits and dashes, at most 32 characters. matches() needs
    // the whole string to match; "$" would also accept a trailing newline.
    private static final Pattern ID_PATTERN = Pattern.compile("[a-z0-9-]{1,32}");

    // Thrown for input the HTTP contract refuses. ApiErrors turns it into a 400.
    static class InvalidInputException extends RuntimeException {
        final String code;

        InvalidInputException(String code) {
            this.code = code;
        }
    }

    private final JsonMapper jsonMapper;

    Validation(JsonMapper jsonMapper) {
        this.jsonMapper = jsonMapper;
    }

    void requireValidId(String holdId) {
        if (!ID_PATTERN.matcher(holdId).matches()) {
            throw new InvalidInputException("INVALID_ID");
        }
    }

    void requireValidMode(String mode) {
        if (!"actor".equals(mode) && !"direct".equals(mode)) {
            throw new InvalidInputException("INVALID_MODE");
        }
    }

    // The body is read as a string and parsed here, not bound as a parameter: Spring would
    // answer a bad body with its own 400 before the ID check ran. Jackson also coerces "5" and
    // 2.5 to the integer 5 and 2 when it binds a record, so the count is read as a JsonNode and
    // only a JSON integer is accepted. Any other body (malformed, "5", 2.5, missing) is refused.
    AddCratesRequest requireValidRequest(String contentType, String body) {
        JsonNode count;
        try {
            count = jsonMapper.readTree(jsonBody(contentType, body)).path("count");
        } catch (RuntimeException e) {
            throw new InvalidInputException("INVALID_COUNT");
        }
        if (!count.isInt() || count.intValue() < 1 || count.intValue() > MAX_COUNT) {
            throw new InvalidInputException("INVALID_COUNT");
        }
        return new AddCratesRequest(count.intValue());
    }

    // A body counts only when it is sent as JSON (Content-Type: application/json), the same as in
    // the other languages of the track. Any other body, or none, is read as an empty body.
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
