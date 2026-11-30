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
        if (!isValidCount(count)) {
            throw new InvalidInputException("INVALID_COUNT");
        }
        return new AddCratesRequest(count.intValue());
    }

    // The body of POST /transfers is read field by field, so each field gets its own error and a
    // bad count doesn't hide valid IDs. The checks run in this order, the same in every language:
    // the from ID, the to ID, the count, then from = to. A field that is missing or has the wrong
    // JSON type fails its own check, and a body that isn't a JSON object has no fields at all, so
    // it fails the first one (INVALID_ID).
    TransferRequest requireValidTransfer(String contentType, String body) {
        JsonNode json;
        try {
            json = jsonMapper.readTree(jsonBody(contentType, body));
        } catch (RuntimeException e) {
            json = null;
        }
        JsonNode from = json == null ? null : json.path("from");
        JsonNode to = json == null ? null : json.path("to");
        JsonNode count = json == null ? null : json.path("count");

        if (!isValidId(from) || !isValidId(to)) {
            throw new InvalidInputException("INVALID_ID");
        }
        if (!isValidCount(count)) {
            throw new InvalidInputException("INVALID_COUNT");
        }
        if (from.stringValue().equals(to.stringValue())) {
            throw new InvalidInputException("SAME_HOLD");
        }
        return new TransferRequest(from.stringValue(), to.stringValue(), count.intValue());
    }

    // A count is a JSON integer from 1 to 1000: "5", 2.5 or a missing field is refused.
    private static boolean isValidCount(JsonNode count) {
        return count != null && count.isInt() && count.intValue() >= 1 && count.intValue() <= MAX_COUNT;
    }

    // Only a JSON string can be an ID: a number or a missing field is refused, not converted.
    private static boolean isValidId(JsonNode id) {
        return id != null && id.isString() && ID_PATTERN.matcher(id.stringValue()).matches();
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
