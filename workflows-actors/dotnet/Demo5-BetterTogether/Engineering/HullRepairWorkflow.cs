using Dapr.Workflow;
using Microsoft.Extensions.Logging;

// The same repair as the HullRepair actor in sensor-grid, as straight-line code: drone, patch,
// cure, wait for the inspection, restore. The actor needs a stage, two reminders and a cancel for
// this. Here Dapr keeps the position: every await is a checkpoint, and after a restart the
// workflow carries on at the line it was waiting on, with the timer and the timeout still running.
// Because Dapr replays RunAsync from the top, it must be deterministic: no DateTime.Now, Random
// or I/O here. Everything that touches the outside world is an activity.
class HullRepairWorkflow : Workflow<RepairInput, RepairOutput>
{
    // How long the workflow waits for the inspection. Both apps read INSPECTION_TIMEOUT_SECONDS
    // (the smoke test sets 5), and the default is 300 seconds. It is read once when the app starts,
    // not in the workflow code: Dapr replays that code, and a value read there could change between
    // a run and its replay.
    private static readonly TimeSpan InspectionWait = TimeSpan.FromSeconds(
        int.TryParse(Environment.GetEnvironmentVariable("INSPECTION_TIMEOUT_SECONDS"), out var seconds) && seconds > 0 ? seconds : 300);

    public override async Task<RepairOutput> RunAsync(WorkflowContext context, RepairInput input)
    {
        // A logger that stays quiet while Dapr replays the workflow, so each line prints once.
        var logger = context.CreateReplaySafeLogger<HullRepairWorkflow>();

        // The custom status is a value you choose. The GET endpoint shows it, so you can see
        // what the workflow is doing without reading its history.
        context.SetCustomStatus("CURING");
        await context.CallActivityAsync(nameof(DispatchDroneActivity), input);
        await context.CallActivityAsync(nameof(ApplyPatchActivity), input);

        // A durable timer: it lives in the Scheduler, so it survives a restart of the app.
        await context.CreateTimer(TimeSpan.FromSeconds(10));
        logger.LogInformation("engineering {RepairId} sealant cured", input.RepairId);

        context.SetCustomStatus("AWAITING_INSPECTION");
        string result;
        try
        {
            // Waits for the external event InspectionPassed, at most InspectionWait. An event
            // that came in during the cure is kept by Dapr, and this line returns at once.
            await context.WaitForExternalEventAsync<object>("InspectionPassed", InspectionWait);
            logger.LogInformation("engineering {RepairId} inspection passed", input.RepairId);
            result = "RESTORED";
        }
        catch (TaskCanceledException)
        {
            // The timeout ran out first. The sensor is still handed back, with another result.
            result = "ESCALATED";
        }

        // The last step calls the actor in sensor-grid. If that call fails (sensor-grid is
        // restarting), a failed activity without a retry policy would fail the whole workflow and
        // leave the sensor in maintenance for good. With this policy (the same as in Demo 2) the
        // workflow waits on a durable timer and tries again. CompleteRepair can be repeated safely.
        var retry = new WorkflowTaskOptions(new WorkflowRetryPolicy(
            maxNumberOfAttempts: 5, firstRetryInterval: TimeSpan.FromSeconds(1), backoffCoefficient: 2.0));
        await context.CallActivityAsync(nameof(RestoreSensorActivity), new RestoreInput(input.RepairId, input.SensorId, result), retry);

        // The workflow's return value is its output.
        return new RepairOutput(input.RepairId, input.SensorId, result);
    }
}

// The workflow's input and output. The property order is the JSON key order.
record RepairInput(string RepairId, string SensorId);

record RepairOutput(string RepairId, string SensorId, string Result);
