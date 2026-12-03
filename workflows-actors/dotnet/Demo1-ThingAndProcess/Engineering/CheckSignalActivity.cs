using Dapr.Workflow;

class CheckSignalActivity(ILogger<CheckSignalActivity> logger) : WorkflowActivity<DiagnosticsInput, int>
{
    public override async Task<int> RunAsync(WorkflowActivityContext context, DiagnosticsInput input)
    {
        // A simulated check that takes a second. A fixed result keeps the demo predictable.
        await Task.Delay(TimeSpan.FromSeconds(1));
        logger.LogInformation("engineering {RunId} signal -42 dB", input.RunId);
        return -42;
    }
}
