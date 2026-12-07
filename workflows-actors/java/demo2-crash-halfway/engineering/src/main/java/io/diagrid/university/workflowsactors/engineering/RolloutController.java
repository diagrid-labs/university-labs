package io.diagrid.university.workflowsactors.engineering;

import io.dapr.workflows.client.DaprWorkflowClient;
import io.dapr.workflows.client.WorkflowState;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/rollouts")
class RolloutController {

    // The nodes of every rollout are fixed in code.
    private static final List<String> SENSORS = List.of("node-a1", "node-a2", "node-a3");

    record RolloutStarted(String rolloutId) {
    }

    record RolloutStatus(String rolloutId, String status, Object output) {
    }

    private final DaprWorkflowClient workflowClient;
    private final Validation validation;

    RolloutController(DaprWorkflowClient workflowClient, Validation validation) {
        this.workflowClient = workflowClient;
        this.validation = validation;
    }

    // Both fields are optional. A missing, null or empty rolloutId becomes rollout- plus 8 hex
    // characters, and a missing version is 2.4.
    @PostMapping
    @ResponseStatus(HttpStatus.ACCEPTED)
    RolloutStarted startRollout(
            @RequestHeader(value = HttpHeaders.CONTENT_TYPE, required = false) String contentType,
            @RequestBody(required = false) String body) {
        Validation.StartRequest request = validation.parse(contentType, body);
        String rolloutId = request.rolloutId() != null && !request.rolloutId().isEmpty()
                ? request.rolloutId()
                : "rollout-" + UUID.randomUUID().toString().replace("-", "").substring(0, 8);
        validation.requireValidId(rolloutId);
        String version = request.version() != null ? request.version() : Validation.DEFAULT_VERSION;
        validation.requireValidVersion(version);

        // The rollout ID becomes the workflow instance ID. The call returns as soon as the sidecar
        // has scheduled the workflow; the workflow itself runs in the background.
        workflowClient.scheduleNewWorkflow("FirmwareRolloutWorkflow",
                new FirmwareRolloutWorkflow.RolloutInput(rolloutId, version, SENSORS), rolloutId);
        return new RolloutStarted(rolloutId);
    }

    @GetMapping("/{rolloutId}")
    RolloutStatus getRollout(@PathVariable String rolloutId) {
        validation.requireValidId(rolloutId);
        // The sidecar reads the workflow's state from the state store. For an unknown ID the Java
        // SDK returns an empty state, without an instance ID, rather than null.
        WorkflowState state = workflowClient.getWorkflowState(rolloutId, true);
        if (state.getWorkflowId().isEmpty()) {
            throw new ApiErrors.RolloutNotFoundException();
        }
        // In-between statuses show as RUNNING, so the learner only sees five statuses. STALLED is
        // not folded because Java SDK 1.19.0's WorkflowRuntimeStatus has no such value.
        String status = switch (state.getRuntimeStatus()) {
            case PENDING, CONTINUED_AS_NEW -> "RUNNING";
            default -> state.getRuntimeStatus().name();
        };
        return new RolloutStatus(rolloutId, status, state.readOutputAs(Object.class));
    }
}
