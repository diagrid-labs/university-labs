package io.diagrid.university.workflowsactors.engineering;

import io.dapr.exceptions.DaprException;
import io.grpc.StatusRuntimeException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestControllerAdvice;

// Turns exceptions into the error bodies of the HTTP contract, in one place, so the controller
// method only describes the happy path.
@RestControllerAdvice
class ApiErrors {

    private static final Logger log = LoggerFactory.getLogger(ApiErrors.class);

    record ErrorBody(String error) {
    }

    // Thrown when a workflow of the burst ended in any status but COMPLETED.
    static class WorkflowEndedException extends RuntimeException {
        WorkflowEndedException(String message) {
            super(message);
        }
    }

    @ExceptionHandler(Validation.InvalidInputException.class)
    @ResponseStatus(HttpStatus.BAD_REQUEST)
    ErrorBody invalidInput(Validation.InvalidInputException e) {
        return new ErrorBody(e.code);
    }

    // A failed workflow call surfaces as a gRPC StatusRuntimeException from the workflow client,
    // a failed actor call (mode=actor) as a DaprException. Both are one 500 to the learner: the
    // burst is one call.
    @ExceptionHandler({StatusRuntimeException.class, DaprException.class, WorkflowEndedException.class})
    @ResponseStatus(HttpStatus.INTERNAL_SERVER_ERROR)
    ErrorBody workflowFailed(RuntimeException e) {
        log.warn("engineering workflow call failed: {}", e.getMessage());
        return new ErrorBody("WORKFLOW_ERROR");
    }
}
