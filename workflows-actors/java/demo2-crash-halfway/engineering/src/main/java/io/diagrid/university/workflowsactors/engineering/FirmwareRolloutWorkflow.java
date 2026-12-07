package io.diagrid.university.workflowsactors.engineering;

import io.dapr.workflows.Workflow;
import io.dapr.workflows.WorkflowStub;
import io.dapr.workflows.WorkflowTaskOptions;
import io.dapr.workflows.WorkflowTaskRetryPolicy;
import java.time.Duration;
import java.util.List;

// Task chaining over a list: one activity per sensor, one after the other. Every await() is a
// checkpoint: Dapr saves the workflow's progress after each finished activity. After a crash the
// workflow restarts, skips the nodes that are done and carries on with the first one that isn't.
// Because Dapr replays the stub from the top, it must be deterministic: no clock, random numbers
// or I/O here. The actor calls happen in the activity.
public class FirmwareRolloutWorkflow implements Workflow {

    // The input of the workflow.
    record RolloutInput(String rolloutId, String version, List<String> sensors) {
    }

    // The workflow's output. The component order is the JSON key order.
    record RolloutOutput(String version, List<String> sensors) {
    }

    @Override
    public WorkflowStub create() {
        return ctx -> {
            RolloutInput input = ctx.getInput(RolloutInput.class);

            // An actor call that fails while the apps are going down ("context canceled") is a
            // failed activity, and an activity that fails without a retry policy fails the whole
            // workflow. With a policy the workflow waits (a durable timer, which survives the
            // restart) and calls the activity again.
            WorkflowTaskOptions retry = new WorkflowTaskOptions(WorkflowTaskRetryPolicy.newBuilder()
                    .setMaxNumberOfAttempts(5)
                    .setFirstRetryInterval(Duration.ofSeconds(1))
                    .setBackoffCoefficient(2.0)
                    .build());

            for (String sensorId : input.sensors()) {
                ctx.callActivity("InstallFirmwareActivity",
                        new InstallFirmwareActivity.InstallInput(sensorId, input.version()), retry, String.class)
                        .await();
            }

            // The result of the stub is its output.
            ctx.complete(new RolloutOutput(input.version(), input.sensors()));
        };
    }
}
