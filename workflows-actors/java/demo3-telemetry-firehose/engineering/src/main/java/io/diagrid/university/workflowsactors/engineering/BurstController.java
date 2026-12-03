package io.diagrid.university.workflowsactors.engineering;

import io.dapr.workflows.client.DaprWorkflowClient;
import io.dapr.workflows.client.WorkflowRuntimeStatus;
import io.dapr.workflows.client.WorkflowState;
import java.time.Duration;
import java.util.UUID;
import java.util.concurrent.TimeoutException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
class BurstController {

    private static final Logger log = LoggerFactory.getLogger(BurstController.class);

    // How many readings a burst sends.
    private static final int BURST_READINGS = 100;

    // The answer of the endpoint. The component order is the JSON key order.
    record BurstResult(String mode, int readings, long durationMs) {
    }

    private final SensorGridClient sensorGrid;
    private final DaprWorkflowClient workflowClient;
    private final Validation validation;

    BurstController(SensorGridClient sensorGrid, DaprWorkflowClient workflowClient, Validation validation) {
        this.sensorGrid = sensorGrid;
        this.workflowClient = workflowClient;
        this.validation = validation;
    }

    // mode is read as an optional parameter and checked by hand: Spring would answer a missing
    // mode with its own 400 body, and the contract has its own error code.
    @PostMapping("/sensors/{sensorId}/burst")
    BurstResult burst(@PathVariable String sensorId, @RequestParam(required = false) String mode) {
        validation.requireValidId(sensorId);
        validation.requireValidMode(mode);

        // One ID per burst, so every workflow of a burst is new and a second burst doesn't
        // collide with the first (finished workflows stay in the state store until they are purged).
        String burstId = UUID.randomUUID().toString().replace("-", "").substring(0, 8);

        // The readings go one after the other, each one finished before the next starts. That
        // measures the cost of one update, not concurrency: sending them at the same time is a
        // different question (see the dapr-actors track). The calls are Monos, and a plain loop
        // in a controller may block on them.
        long started = System.nanoTime();
        for (int i = 1; i <= BURST_READINGS; i++) {
            // Reading i counts from 1: 40.5, 41.0, 41.5, 42.0, 40.0, ... The 100th reading is 40.0.
            double hullTempC = 40 + (i % 5) * 0.5;

            if (mode.equals("actor")) {
                // One actor call. The actor saves its state and answers.
                sensorGrid.hullSensor(sensorId).recordReading(hullTempC).block();
            } else {
                // One workflow per reading. Scheduling returns at once, so the endpoint waits for
                // the workflow to complete before it sends the next reading. Each workflow keeps
                // its own history in the state store until it is purged.
                String instanceId = "reading-" + burstId + "-" + i;
                workflowClient.scheduleNewWorkflow("RecordReadingWorkflow",
                        new RecordReadingWorkflow.ReadingInput(sensorId, hullTempC), instanceId);
                WorkflowState state = waitForCompletion(instanceId);
                if (state == null || state.getRuntimeStatus() != WorkflowRuntimeStatus.COMPLETED) {
                    throw new ApiErrors.WorkflowEndedException("workflow " + instanceId + " ended as "
                            + (state == null ? "unknown" : state.getRuntimeStatus()));
                }
            }
        }
        long durationMs = (System.nanoTime() - started) / 1_000_000;

        // The duration is shown, not compared: the demo is about what each way writes and keeps.
        log.info("engineering burst {} mode={} readings={} durationMs={}", sensorId, mode, BURST_READINGS, durationMs);
        return new BurstResult(mode, BURST_READINGS, durationMs);
    }

    // The client gives up after the timeout, so a stuck workflow can't hang the request.
    private WorkflowState waitForCompletion(String instanceId) {
        try {
            return workflowClient.waitForWorkflowCompletion(instanceId, Duration.ofSeconds(30), false);
        } catch (TimeoutException e) {
            throw new ApiErrors.WorkflowEndedException("workflow " + instanceId + " did not complete in time");
        }
    }
}
