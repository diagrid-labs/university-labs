package io.diagrid.university.actors.operations;

import java.util.regex.Pattern;
import org.springframework.stereotype.Component;

// The input rules, the same in every language of the track. The controller checks them before
// it calls an actor.
@Component
class Validation {

    // Deck IDs are lowercase letters, digits and dashes, at most 32 characters. matches() needs
    // the whole string to match; "$" would also accept a trailing newline.
    private static final Pattern ID_PATTERN = Pattern.compile("[a-z0-9-]{1,32}");

    // Thrown for input the HTTP contract refuses. ApiErrors turns it into a 400.
    static class InvalidInputException extends RuntimeException {
        final String code;

        InvalidInputException(String code) {
            this.code = code;
        }
    }

    void requireValidId(String deckId) {
        if (!ID_PATTERN.matcher(deckId).matches()) {
            throw new InvalidInputException("INVALID_ID");
        }
    }
}
