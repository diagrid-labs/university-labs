package io.diagrid.university.workflowsactors.engineering;

import java.util.regex.Pattern;
import org.springframework.stereotype.Component;

// The input rules, the same in every language of the track.
@Component
class Validation {

    // Lowercase letters, digits and dashes, at most 40 characters. matches() needs the whole
    // string to match; "$" would also accept a trailing newline.
    private static final Pattern ID_PATTERN = Pattern.compile("[a-z0-9-]{1,40}");

    // Thrown for input the HTTP contract refuses. ApiErrors turns it into a 400.
    static class InvalidInputException extends RuntimeException {
        final String code;

        InvalidInputException(String code) {
            this.code = code;
        }
    }

    void requireValidId(String id) {
        if (!ID_PATTERN.matcher(id).matches()) {
            throw new InvalidInputException("INVALID_ID");
        }
    }

    // mode is null when the query parameter is missing.
    void requireValidMode(String mode) {
        if (!"actor".equals(mode) && !"workflow".equals(mode)) {
            throw new InvalidInputException("INVALID_MODE");
        }
    }
}
