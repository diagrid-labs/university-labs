package io.diagrid.university.workflowsactors.engineering;

import io.dapr.durabletask.TaskCanceledException;
import io.dapr.workflows.Workflow;
import io.dapr.workflows.WorkflowStub;
import io.dapr.workflows.WorkflowTaskOptions;
import io.dapr.workflows.WorkflowTaskRetryPolicy;
import java.time.Duration;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

// The same repair as the HullRepair actor in sensor-grid, as straight-line code: drone, patch,
// cure, wait for the inspection, restore. The actor needs a stage, two reminders and an
// unregister for this. Here Dapr keeps the position: every await() is a checkpoint, and after a
// restart the workflow carries on at the line it was waiting on, with the timer and the timeout
// still running.
// Because Dapr runs the stub again from the top (a replay), the code must be deterministic: no
// clock, random numbers or I/O here. Everything that touches the outside world is an activity.
public class HullRepairWorkflow implements Workflow {

    private static final Logger log = LoggerFactory.getLogger(HullRepairWorkflow.class);

    // The input of the workflow, and of the drone and patch activities.
    record RepairInput(String repairId, String sensorId) {
    }

    // The workflow's output. The component order is the JSON key order.
    record RepairOutput(String repairId, String sensorId, String result) {
    }

    // The input of the restore activity.
    record RestoreInput(String repairId, String sensorId, String result) {
    }

    // How long the workflow waits for the inspection. Both apps read INSPECTION_TIMEOUT_SECONDS
    // (the smoke test sets 5), and the default is 300 seconds. It is read once when the app starts,
    // not in the workflow code: Dapr replays that code, and a value read there could change between
    // a run and its replay.
    private static final Duration INSPECTION_WAIT = Duration.ofSeconds(inspectionTimeoutSeconds());

    private static long inspectionTimeoutSeconds() {
        try {
            long seconds = Long.parseLong(System.getenv("INSPECTION_TIMEOUT_SECONDS"));
            return seconds > 0 ? seconds : 300;
        } catch (NumberFormatException e) {
            return 300;
        }
    }

    @Override
    public WorkflowStub create() {
        return ctx -> {
            RepairInput input = ctx.getInput(RepairInput.class);

            // The custom status is a value you choose. The GET endpoint shows it, so you can see
            // what the workflow is doing without reading its history.
            ctx.setCustomStatus("CURING");
            ctx.callActivity("DispatchDroneActivity", input).await();
            ctx.callActivity("ApplyPatchActivity", input).await();

            // A durable timer: it lives in the Scheduler, so it survives a restart of the app.
            ctx.createTimer(Duration.ofSeconds(10)).await();
            // Dapr runs this stub again from the top after each await(), so the line is logged
            // only when the workflow is not replaying. That way it shows up once.
            if (!ctx.isReplaying()) {
                log.info("engineering {} sealant cured", input.repairId());
            }

            ctx.setCustomStatus("AWAITING_INSPECTION");
            String result;
            try {
                // Waits for the external event InspectionPassed, at most INSPECTION_WAIT. An event
                // that came in during the cure is kept by Dapr, and this line returns at once.
                ctx.waitForExternalEvent("InspectionPassed", INSPECTION_WAIT).await();
                if (!ctx.isReplaying()) {
                    log.info("engineering {} inspection passed", input.repairId());
                }
                result = "RESTORED";
            } catch (TaskCanceledException e) {
                // The timeout ran out first. The sensor is still handed back, with another result.
                result = "ESCALATED";
            }

            // The restore calls the sensor in sensor-grid. If that app is restarting, the call
            // fails, and an activity that fails without a retry policy fails the whole workflow:
            // the sensor would stay in maintenance for good. With a policy the workflow waits (a
            // durable timer) and calls the activity again. completeRepair is safe to repeat.
            WorkflowTaskOptions retry = new WorkflowTaskOptions(WorkflowTaskRetryPolicy.newBuilder()
                    .setMaxNumberOfAttempts(5)
                    .setFirstRetryInterval(Duration.ofSeconds(1))
                    .setBackoffCoefficient(2.0)
                    .build());
            ctx.callActivity("RestoreSensorActivity",
                    new RestoreInput(input.repairId(), input.sensorId(), result), retry).await();

            // The result of the stub is its output.
            ctx.complete(new RepairOutput(input.repairId(), input.sensorId(), result));
        };
    }
}
