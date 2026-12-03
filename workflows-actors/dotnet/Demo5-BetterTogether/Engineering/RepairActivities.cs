using Dapr.Workflow;

// Activities are where a workflow touches the outside world. In this demo they only simulate the
// work: a drone flight and a patch take about a second each. Dapr runs an activity at least once.

class DispatchDroneActivity(ILogger<DispatchDroneActivity> logger) : WorkflowActivity<RepairInput, object?>
{
    public override async Task<object?> RunAsync(WorkflowActivityContext context, RepairInput input)
    {
        await Task.Delay(TimeSpan.FromSeconds(1));
        logger.LogInformation("engineering {RepairId} drone dispatched to {SensorId}", input.RepairId, input.SensorId);
        return null;
    }
}

class ApplyPatchActivity(ILogger<ApplyPatchActivity> logger) : WorkflowActivity<RepairInput, object?>
{
    public override async Task<object?> RunAsync(WorkflowActivityContext context, RepairInput input)
    {
        await Task.Delay(TimeSpan.FromSeconds(1));
        logger.LogInformation("engineering {RepairId} patch applied", input.RepairId);
        return null;
    }
}

// Runs either way, with RESTORED after the inspection or ESCALATED after the timeout, so the sensor
// never stays in maintenance. It tells the HullSensor actor in sensor-grid that the repair is over.
//
// The actor call is in an activity, not in the workflow, because Dapr replays the workflow code
// and may run it many times: a call made there would be repeated on every replay. An activity
// runs its code once per attempt, and Dapr remembers its result. It runs at least once, which is
// fine here: CompleteRepair sets the same values every time.
class RestoreSensorActivity(SensorGridClient sensorGrid, ILogger<RestoreSensorActivity> logger) : WorkflowActivity<RestoreInput, object?>
{
    public override async Task<object?> RunAsync(WorkflowActivityContext context, RestoreInput input)
    {
        await sensorGrid.HullSensor(input.SensorId).CompleteRepair(input.Result);
        logger.LogInformation("engineering {RepairId} {SensorId} restored", input.RepairId, input.SensorId);
        return null;
    }
}

record RestoreInput(string RepairId, string SensorId, string Result);
