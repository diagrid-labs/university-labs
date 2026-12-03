package io.diagrid.university.workflowsactors.engineering;

import io.dapr.workflows.client.WorkflowInstanceAlreadyExistsException;
import io.grpc.StatusRuntimeException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestControllerAdvice;

// Turns exceptions into the error bodies of the HTTP contract, in one place, so the controller
// methods only describe the happy path.
@RestControllerAdvice
class ApiErrors {

    private static final Logger log = LoggerFactory.getLogger(ApiErrors.class);

    record ErrorBody(String error) {
    }

    // Thrown for a run ID the workflow engine doesn't know.
    static class DiagnosticsNotFoundException extends RuntimeException {
    }

    @ExceptionHandler(DiagnosticsNotFoundException.class)
    @ResponseStatus(HttpStatus.NOT_FOUND)
    ErrorBody diagnosticsNotFound() {
        return new ErrorBody("DIAGNOSTICS_NOT_FOUND");
    }

    // Thrown for a run or sensor ID that breaks the ID rule.
    static class InvalidIdException extends RuntimeException {
    }

    // A body Spring can't read (broken JSON) has no valid IDs either, so it gets the same answer
    // instead of Spring's own 400.
    @ExceptionHandler({InvalidIdException.class, HttpMessageNotReadableException.class})
    @ResponseStatus(HttpStatus.BAD_REQUEST)
    ErrorBody invalidId() {
        return new ErrorBody("INVALID_ID");
    }

    // A failed workflow call surfaces as a gRPC StatusRuntimeException from the workflow client.
    // Starting an ID that is still running surfaces as WorkflowInstanceAlreadyExistsException
    // instead, and is the same 500 to the learner.
    @ExceptionHandler({StatusRuntimeException.class, WorkflowInstanceAlreadyExistsException.class})
    @ResponseStatus(HttpStatus.INTERNAL_SERVER_ERROR)
    ErrorBody workflowFailed(RuntimeException e) {
        log.warn("engineering workflow call failed: {}", e.getMessage());
        return new ErrorBody("WORKFLOW_ERROR");
    }
}
