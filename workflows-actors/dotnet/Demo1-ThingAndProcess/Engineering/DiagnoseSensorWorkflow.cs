using Dapr.Workflow;

// Task chaining: run the three checks one after the other. Every await is a checkpoint, so after
// a crash the chain carries on with the first check that has not finished.
// Because Dapr replays RunAsync from the top, it must be deterministic: no DateTime.Now,
// Random, I/O or Task.Delay here. Those belong in activities.
// The workflow doesn't touch the HullSensor actor: it only runs the checks. (Dapr itself runs
// the workflow as an actor, but that is the sidecar's business, not this code's.)
class DiagnoseSensorWorkflow : Workflow<DiagnosticsInput, DiagnosticsResult>
{
    public override async Task<DiagnosticsResult> RunAsync(WorkflowContext context, DiagnosticsInput input)
    {
        // A logger that stays quiet while Dapr replays this method, so each line shows up once.
        var logger = context.CreateReplaySafeLogger<DiagnoseSensorWorkflow>();

        var power = await context.CallActivityAsync<string>(nameof(CheckPowerActivity), input);
        var signalDb = await context.CallActivityAsync<int>(nameof(CheckSignalActivity), input);
        var drift = await context.CallActivityAsync<double>(nameof(CheckCalibrationActivity), input);

        // The verdict is the workflow's own decision: the checks pass when power is OK and the
        // drift is small. With the fixed check values it is always PASS.
        var verdict = power == "OK" && drift < 1.0 ? "PASS" : "FAIL";
        logger.LogInformation("engineering {RunId} verdict {Verdict}", input.RunId, verdict);
        // The workflow's return value is its output.
        return new DiagnosticsResult(input.SensorId, power, signalDb, drift, verdict);
    }
}

// The workflow's input and output. The property order is the JSON key order.
record DiagnosticsInput(string RunId, string SensorId);

record DiagnosticsResult(string SensorId, string Power, int SignalDb, double CalibrationDrift, string Verdict);
