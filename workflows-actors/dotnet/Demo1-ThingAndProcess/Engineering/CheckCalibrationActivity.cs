using Dapr.Workflow;

class CheckCalibrationActivity(ILogger<CheckCalibrationActivity> logger) : WorkflowActivity<DiagnosticsInput, double>
{
    public override async Task<double> RunAsync(WorkflowActivityContext context, DiagnosticsInput input)
    {
        // A simulated check that takes a second. A fixed result keeps the demo predictable.
        await Task.Delay(TimeSpan.FromSeconds(1));
        logger.LogInformation("engineering {RunId} calibration drift 0.4", input.RunId);
        return 0.4;
    }
}
