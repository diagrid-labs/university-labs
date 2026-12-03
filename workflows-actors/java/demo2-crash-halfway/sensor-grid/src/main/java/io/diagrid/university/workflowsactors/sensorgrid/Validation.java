package io.diagrid.university.workflowsactors.sensorgrid;

import java.util.regex.Pattern;
import org.springframework.http.InvalidMediaTypeException;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

// The input rules, the same in every language of the track. The controller checks them before
// it calls an actor, and the actor checks the reading too.
@Component
class Validation {

    static final double MIN_HULL_TEMP_C = -273;
    static final double MAX_HULL_TEMP_C = 2000;

    // Sensor IDs are lowercase letters, digits and dashes, at most 40 characters. matches() needs
    // the whole string to match; "$" would also accept a trailing newline.
    private static final Pattern ID_PATTERN = Pattern.compile("[a-z0-9-]{1,40}");

    // A firmware version is two numbers with a dot, such as 2.4.
    private static final Pattern VERSION_PATTERN = Pattern.compile("[0-9]+\\.[0-9]+");

    // A rollout without a version installs this one.
    static final String DEFAULT_VERSION = "2.4";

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

    void requireValidId(String sensorId) {
        if (!ID_PATTERN.matcher(sensorId).matches()) {
            throw new InvalidInputException("INVALID_ID");
        }
    }

    // A hull temperature is a number from -273 to 2000.
    static boolean isValidReading(double hullTempC) {
        return hullTempC >= MIN_HULL_TEMP_C && hullTempC <= MAX_HULL_TEMP_C;
    }

    static boolean isValidVersion(String version) {
        return version != null && VERSION_PATTERN.matcher(version).matches();
    }

    // The version of a rollout request. No body, {}, or "version": null means the default 2.4. A
    // version that is present must be a string like 2.4: an empty string, a number or a body that
    // is not JSON is INVALID_VERSION.
    String requireValidVersion(String contentType, String body) {
        String json = jsonBody(contentType, body);
        if (json.isBlank()) {
            return DEFAULT_VERSION;
        }
        JsonNode root;
        try {
            root = jsonMapper.readTree(json);
        } catch (RuntimeException e) {
            throw new InvalidInputException("INVALID_VERSION");
        }
        if (root.isNull()) {
            return DEFAULT_VERSION;
        }
        JsonNode version = root.path("version");
        if (root.isObject() && (version.isMissingNode() || version.isNull())) {
            return DEFAULT_VERSION;
        }
        if (!root.isObject() || !version.isString() || !isValidVersion(version.stringValue())) {
            throw new InvalidInputException("INVALID_VERSION");
        }
        return version.stringValue();
    }

    // The body is read as a string and parsed here, not bound as a parameter: Spring would
    // answer a bad body with its own 400 before the ID check ran. Jackson would also coerce the
    // string "95" to the number 95 when it binds a record, so the reading is read as a JsonNode
    // and only a JSON number is accepted (isNumber()). Any other body (malformed, "95", missing,
    // out of range) is refused.
    double requireValidReading(String contentType, String body) {
        JsonNode reading;
        try {
            reading = jsonMapper.readTree(jsonBody(contentType, body)).path("hullTempC");
        } catch (RuntimeException e) {
            throw new InvalidInputException("INVALID_READING");
        }
        if (!reading.isNumber() || !isValidReading(reading.doubleValue())) {
            throw new InvalidInputException("INVALID_READING");
        }
        return reading.doubleValue();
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
