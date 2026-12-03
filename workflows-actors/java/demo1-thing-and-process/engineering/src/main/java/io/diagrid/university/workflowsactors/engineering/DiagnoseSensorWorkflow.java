package io.diagrid.university.workflowsactors.engineering;

import io.dapr.workflows.Workflow;
import io.dapr.workflows.WorkflowStub;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

// Task chaining: run the three checks one after the other. Every await() is a checkpoint, so
// after a crash the chain carries on with the first check that has not finished.
// Because Dapr runs the stub again from the top (a replay), the code must be deterministic: no
// clock, random numbers, I/O or Thread.sleep here. Those belong in activities.
// The workflow doesn't touch the HullSensor actor: it only runs the checks. (Dapr itself runs
// the workflow as an actor, but that is the sidecar's business, not this code.)
public class DiagnoseSensorWorkflow implements Workflow {

    private static final Logger log = LoggerFactory.getLogger(DiagnoseSensorWorkflow.class);

    // The input of the workflow, and of each activity.
    record Diagnostics(String runId, String sensorId) {
    }

    // The workflow's output. The component order is the JSON key order.
    record DiagnosticsResult(String sensorId, String power, int signalDb, double calibrationDrift,
            String verdict) {
    }

    @Override
    public WorkflowStub create() {
        return ctx -> {
            Diagnostics diagnostics = ctx.getInput(Diagnostics.class);
            String power = ctx.callActivity("CheckPowerActivity", diagnostics, String.class).await();
            int signalDb = ctx.callActivity("CheckSignalActivity", diagnostics, Integer.class).await();
            double drift = ctx.callActivity("CheckCalibrationActivity", diagnostics, Double.class).await();

            // The verdict is the workflow's own decision: the checks pass when power is OK and the
            // drift is small. With the fixed check values it is always PASS.
            String verdict = power.equals("OK") && drift < 1.0 ? "PASS" : "FAIL";
            // Dapr runs this stub again from the top after each await(), so the line is logged
            // only when the workflow is not replaying. That way it shows up once.
            if (!ctx.isReplaying()) {
                log.info("engineering {} verdict {}", diagnostics.runId(), verdict);
            }
            // The result of the stub is its output.
            ctx.complete(new DiagnosticsResult(diagnostics.sensorId(), power, signalDb, drift, verdict));
        };
    }
}
