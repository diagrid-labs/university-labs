package io.diagrid.university.actors.operations;

import io.dapr.exceptions.DaprException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestControllerAdvice;

// Turns exceptions into the error bodies of the HTTP contract, in one place, so the controller
// methods only describe the happy path. It is limited to the app's controllers: the SDK's own
// controller hosts the actors in this same app, and an unscoped advice would also catch the
// exceptions thrown inside actor methods and hide them from the runtime.
@RestControllerAdvice(assignableTypes = {HoldController.class, TransferController.class})
class ApiErrors {

    private static final Logger log = LoggerFactory.getLogger(ApiErrors.class);

    record ErrorBody(String error) {
    }

    @ExceptionHandler(Validation.InvalidInputException.class)
    @ResponseStatus(HttpStatus.BAD_REQUEST)
    ErrorBody invalidInput(Validation.InvalidInputException e) {
        return new ErrorBody(e.code);
    }

    // The quartermaster refused the transfer, such as INSUFFICIENT_CRATES. The reason is the
    // error code.
    @ExceptionHandler(TransferRefusedException.class)
    @ResponseStatus(HttpStatus.CONFLICT)
    ErrorBody transferRefused(TransferRefusedException e) {
        return new ErrorBody(e.reason);
    }

    // A failed actor call (the sidecar is down, the actor threw) surfaces as a DaprException.
    @ExceptionHandler(DaprException.class)
    @ResponseStatus(HttpStatus.INTERNAL_SERVER_ERROR)
    ErrorBody actorCallFailed(DaprException e) {
        log.warn("operations actor call failed: {}", e.getMessage());
        return new ErrorBody("ACTOR_CALL_FAILED");
    }
}
