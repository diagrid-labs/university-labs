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

// Runs either way, with RESTORED after the inspection or ESCALATED after the timeout. In this
// demo it only logs. Demo 5 makes it call the HullSensor actor.
class RestoreSensorActivity(ILogger<RestoreSensorActivity> logger) : WorkflowActivity<RestoreInput, object?>
{
    public override Task<object?> RunAsync(WorkflowActivityContext context, RestoreInput input)
    {
        logger.LogInformation("engineering {RepairId} {SensorId} restored", input.RepairId, input.SensorId);
        return Task.FromResult<object?>(null);
    }
}

record RestoreInput(string RepairId, string SensorId, string Result);
