using Dapr.Workflow;

// Task chaining over a list: one activity per sensor, one after the other. Every await is a
// checkpoint: Dapr saves the workflow's progress after each finished activity. After a crash the
// workflow restarts, skips the nodes that are done and carries on with the first one that isn't.
// Because Dapr replays RunAsync from the top, it must be deterministic: no DateTime.Now, Random
// or I/O here. The actor calls happen in the activity.
class FirmwareRolloutWorkflow : Workflow<RolloutInput, RolloutOutput>
{
    public override async Task<RolloutOutput> RunAsync(WorkflowContext context, RolloutInput input)
    {
        // An actor call that fails while the apps are going down ("context canceled") is a failed
        // activity, and an activity that fails without a retry policy fails the whole workflow.
        // With a policy the workflow waits (a durable timer, which survives the restart) and
        // calls the activity again.
        var retry = new WorkflowTaskOptions(new WorkflowRetryPolicy(
            maxNumberOfAttempts: 5, firstRetryInterval: TimeSpan.FromSeconds(1), backoffCoefficient: 2.0));

        foreach (var sensorId in input.Sensors)
        {
            await context.CallActivityAsync<string>(nameof(InstallFirmwareActivity), new InstallInput(sensorId, input.Version), retry);
        }

        // The workflow's return value is its output.
        return new RolloutOutput(input.Version, input.Sensors);
    }
}

// The workflow's input and output. The property order is the JSON key order.
record RolloutInput(string RolloutId, string Version, string[] Sensors);

record RolloutOutput(string Version, string[] Sensors);
