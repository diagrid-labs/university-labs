package io.diagrid.university.workflowsactors.engineering;

import io.dapr.durabletask.DurableTaskClient;
import io.dapr.workflows.client.DaprWorkflowClient;
import io.dapr.workflows.client.WorkflowInstanceAlreadyExistsException;
import io.dapr.workflows.client.WorkflowState;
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
@RequestMapping("/repairs")
class RepairController {

    // What a start or an accepted inspection answers (202).
    record RepairAccepted(String repairId) {
    }

    // customStatus is what the workflow last set: CURING or AWAITING_INSPECTION. It is null before
    // the workflow has run its first line. The component order is the JSON key order.
    record RepairStatus(String repairId, String status, String customStatus, Object output) {
    }

    private final DaprWorkflowClient workflowClient;
    private final DurableTaskClient durableTaskClient;
    private final Validation validation;

    RepairController(DaprWorkflowClient workflowClient, DurableTaskClient durableTaskClient, Validation validation) {
        this.workflowClient = workflowClient;
        this.durableTaskClient = durableTaskClient;
        this.validation = validation;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.ACCEPTED)
    RepairAccepted startRepair(
            @RequestHeader(value = HttpHeaders.CONTENT_TYPE, required = false) String contentType,
            @RequestBody(required = false) String body) {
        Validation.StartRequest request = validation.parse(contentType, body);
        validation.requireValidId(request.repairId());
        validation.requireValidId(request.sensorId());

        // The repair ID becomes the workflow instance ID. The call returns as soon as the sidecar
        // has scheduled the workflow; the workflow itself runs in the background.
        try {
            workflowClient.scheduleNewWorkflow("HullRepairWorkflow",
                    new HullRepairWorkflow.RepairInput(request.repairId(), request.sensorId()), request.repairId());
        } catch (WorkflowInstanceAlreadyExistsException e) {
            // Dapr refuses an ID that still runs, and the SDK reports it with this exception. The
            // sensor in sensor-grid needs to tell that apart from a real failure, so it gets its
            // own 409.
            throw new ApiErrors.RepairAlreadyExistsException();
        }
        return new RepairAccepted(request.repairId());
    }

    @GetMapping("/{repairId}")
    RepairStatus getRepair(@PathVariable String repairId) {
        validation.requireValidId(repairId);

        WorkflowState state = requireRepair(repairId, true);
        // The custom status was saved as a JSON string. It is null until the workflow ran its
        // first line.
        String customStatus = durableTaskClient.getInstanceMetadata(repairId, true).readCustomStatusAs(String.class);
        return new RepairStatus(repairId, status(state), customStatus, state.readOutputAs(Object.class));
    }

    @PostMapping("/{repairId}/inspection")
    @ResponseStatus(HttpStatus.ACCEPTED)
    RepairAccepted passInspection(@PathVariable String repairId) {
        validation.requireValidId(repairId);

        WorkflowState state = requireRepair(repairId, false);
        if (!status(state).equals("RUNNING")) {
            throw new ApiErrors.NotAwaitingInspectionException();
        }
        // Raise the event InspectionPassed on the workflow. It has no payload. An event that
        // arrives during the cure is kept, and the workflow uses it as soon as it waits.
        workflowClient.raiseEvent(repairId, "InspectionPassed", null);
        return new RepairAccepted(repairId);
    }

    // The sidecar reads the workflow's state from the state store. For an unknown ID the Java SDK
    // returns an empty state, without an instance ID, rather than null.
    private WorkflowState requireRepair(String repairId, boolean withOutput) {
        WorkflowState state = workflowClient.getWorkflowState(repairId, withOutput);
        if (state.getWorkflowId().isEmpty()) {
            throw new ApiErrors.RepairNotFoundException();
        }
        return state;
    }

    // In-between statuses show as RUNNING, so the learner only sees five statuses. STALLED is
    // not folded because Java SDK 1.19.0's WorkflowRuntimeStatus has no such value.
    private static String status(WorkflowState state) {
        return switch (state.getRuntimeStatus()) {
            case PENDING, CONTINUED_AS_NEW -> "RUNNING";
            default -> state.getRuntimeStatus().name();
        };
    }
}
