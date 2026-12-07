package io.diagrid.university.workflowsactors.engineering;

import io.dapr.workflows.client.DaprWorkflowClient;
import io.dapr.workflows.client.WorkflowState;
import java.util.UUID;
import java.util.regex.Pattern;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/diagnostics")
class DiagnosticsController {

    // Run and sensor IDs are lowercase letters, digits and dashes, at most 40 characters.
    // matches() needs the whole string to match; "$" would also accept a trailing newline.
    private static final Pattern ID_PATTERN = Pattern.compile("[a-z0-9-]{1,40}");

    // Both fields are optional. A missing, null or empty runId becomes diag- plus 8 hex
    // characters, and a missing sensorId becomes node-a1. The fields are typed Object, not String,
    // because Jackson turns a JSON number or boolean into a String field without complaint, so
    // {"runId":5} would pass as "5". Object keeps the real JSON type, and a non-string value
    // fails the ID check like the other languages do.
    record DiagnosticsRequest(Object runId, Object sensorId) {
        DiagnosticsRequest {
            sensorId = sensorId != null && !"".equals(sensorId) ? sensorId : "node-a1";
        }
    }

    record DiagnosticsStarted(String runId) {
    }

    record DiagnosticsStatus(String runId, String status, Object output) {
    }

    private final DaprWorkflowClient workflowClient;

    DiagnosticsController(DaprWorkflowClient workflowClient) {
        this.workflowClient = workflowClient;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.ACCEPTED)
    DiagnosticsStarted startDiagnostics(@RequestBody(required = false) DiagnosticsRequest request) {
        DiagnosticsRequest body = request != null ? request : new DiagnosticsRequest(null, null);
        Object runId = body.runId() != null && !"".equals(body.runId())
                ? body.runId()
                : "diag-" + UUID.randomUUID().toString().substring(0, 8);
        requireValidId(runId);
        requireValidId(body.sensorId());
        String runIdText = (String) runId;
        String sensorId = (String) body.sensorId();
        // The run ID becomes the workflow instance ID. The call returns as soon as the sidecar
        // has scheduled the workflow; the workflow itself runs in the background.
        workflowClient.scheduleNewWorkflow("DiagnoseSensorWorkflow",
                new DiagnoseSensorWorkflow.Diagnostics(runIdText, sensorId), runIdText);
        return new DiagnosticsStarted(runIdText);
    }

    @GetMapping("/{runId}")
    DiagnosticsStatus getDiagnostics(@PathVariable String runId) {
        requireValidId(runId);
        // The sidecar reads the workflow's state from the state store. For an unknown ID the Java
        // SDK returns an empty state, without an instance ID, rather than null.
        WorkflowState state = workflowClient.getWorkflowState(runId, true);
        if (state.getWorkflowId().isEmpty()) {
            throw new ApiErrors.DiagnosticsNotFoundException();
        }
        // In-between statuses show as RUNNING, so the learner only sees five statuses. STALLED is
        // not folded because Java SDK 1.19.0's WorkflowRuntimeStatus has no such value.
        String status = switch (state.getRuntimeStatus()) {
            case PENDING, CONTINUED_AS_NEW -> "RUNNING";
            default -> state.getRuntimeStatus().name();
        };
        return new DiagnosticsStatus(runId, status, state.readOutputAs(Object.class));
    }

    private static void requireValidId(Object id) {
        if (!(id instanceof String text) || !ID_PATTERN.matcher(text).matches()) {
            throw new ApiErrors.InvalidIdException();
        }
    }
}
