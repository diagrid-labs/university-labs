package io.diagrid.university.workflowsactors.sensorgrid;

import io.dapr.exceptions.DaprException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestControllerAdvice;

// Turns exceptions into the error bodies of the HTTP contract, in one place, so the controller
// methods only describe the happy path. It is limited to the app's controller: the SDK's own
// controller hosts the actors in this same app, and an unscoped advice would also catch the
// exceptions thrown inside actor methods and hide them from the runtime.
@RestControllerAdvice(assignableTypes = RepairController.class)
class ApiErrors {

    private static final Logger log = LoggerFactory.getLogger(ApiErrors.class);

    record ErrorBody(String error) {
    }

    // Thrown for a repair ID that was never started.
    static class RepairNotFoundException extends RuntimeException {
    }

    @ExceptionHandler(RepairNotFoundException.class)
    @ResponseStatus(HttpStatus.NOT_FOUND)
    ErrorBody repairNotFound() {
        return new ErrorBody("REPAIR_NOT_FOUND");
    }

    @ExceptionHandler(Validation.InvalidInputException.class)
    @ResponseStatus(HttpStatus.BAD_REQUEST)
    ErrorBody invalidInput(Validation.InvalidInputException e) {
        return new ErrorBody(e.code);
    }

    // A failed actor call (the sidecar is down, the actor threw) surfaces as a DaprException.
    @ExceptionHandler(DaprException.class)
    @ResponseStatus(HttpStatus.INTERNAL_SERVER_ERROR)
    ErrorBody actorCallFailed(DaprException e) {
        log.warn("sensor-grid actor call failed: {}", e.getMessage());
        return new ErrorBody("ACTOR_CALL_FAILED");
    }
}
