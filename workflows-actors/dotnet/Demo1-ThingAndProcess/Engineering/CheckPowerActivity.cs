using Dapr.Workflow;

class CheckPowerActivity(ILogger<CheckPowerActivity> logger) : WorkflowActivity<DiagnosticsInput, string>
{
    public override async Task<string> RunAsync(WorkflowActivityContext context, DiagnosticsInput input)
    {
        // A simulated check that takes a second. A fixed result keeps the demo predictable.
        await Task.Delay(TimeSpan.FromSeconds(1));
        logger.LogInformation("engineering {RunId} power OK", input.RunId);
        return "OK";
    }
}
