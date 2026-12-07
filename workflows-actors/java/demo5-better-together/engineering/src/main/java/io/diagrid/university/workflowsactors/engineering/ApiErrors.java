package io.diagrid.university.workflowsactors.engineering;

import io.grpc.StatusRuntimeException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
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

    // Thrown for a repair ID the workflow engine doesn't know.
    static class RepairNotFoundException extends RuntimeException {
    }

    // Thrown when an inspection arrives for a repair that is no longer running.
    static class NotAwaitingInspectionException extends RuntimeException {
    }

    // Thrown when a start asks for a repair ID that is still running.
    static class RepairAlreadyExistsException extends RuntimeException {
    }

    @ExceptionHandler(RepairAlreadyExistsException.class)
    @ResponseStatus(HttpStatus.CONFLICT)
    ErrorBody repairAlreadyExists() {
        return new ErrorBody("REPAIR_ALREADY_EXISTS");
    }

    @ExceptionHandler(RepairNotFoundException.class)
    @ResponseStatus(HttpStatus.NOT_FOUND)
    ErrorBody repairNotFound() {
        return new ErrorBody("REPAIR_NOT_FOUND");
    }

    @ExceptionHandler(NotAwaitingInspectionException.class)
    @ResponseStatus(HttpStatus.CONFLICT)
    ErrorBody notAwaitingInspection() {
        return new ErrorBody("NOT_AWAITING_INSPECTION");
    }

    @ExceptionHandler(Validation.InvalidInputException.class)
    @ResponseStatus(HttpStatus.BAD_REQUEST)
    ErrorBody invalidInput(Validation.InvalidInputException e) {
        return new ErrorBody(e.code);
    }

    // A failed workflow call surfaces as a gRPC StatusRuntimeException from the workflow client.
    @ExceptionHandler(StatusRuntimeException.class)
    @ResponseStatus(HttpStatus.INTERNAL_SERVER_ERROR)
    ErrorBody workflowFailed(StatusRuntimeException e) {
        log.warn("engineering workflow call failed: {}", e.getMessage());
        return new ErrorBody("WORKFLOW_ERROR");
    }
}
