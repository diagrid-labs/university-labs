using Dapr.Workflow;

// The activity calls the HullSensor actor in sensor-grid. Dapr runs an activity at least once:
// when the app crashes while it is running (here: during the 3 second install), the activity
// runs again after the restart. That is why InstallFirmware has to be idempotent: installing
// a version a sensor already has changes nothing.
class InstallFirmwareActivity(SensorGridClient sensorGrid) : WorkflowActivity<InstallInput, string>
{
    public override async Task<string> RunAsync(WorkflowActivityContext context, InstallInput input) =>
        await sensorGrid.HullSensor(input.SensorId).InstallFirmware(input.Version);
}

record InstallInput(string SensorId, string Version);
