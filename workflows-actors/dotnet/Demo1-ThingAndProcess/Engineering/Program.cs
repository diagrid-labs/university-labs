using System.Text.Json;
using Dapr.Workflow;

var builder = WebApplication.CreateBuilder(args);
// Adds the workflow runtime, which connects to the sidecar and runs the workflow and activity
// code it is sent, and a DaprWorkflowClient that starts and inspects workflows. The SDK finds
// every Workflow and WorkflowActivity class in the project and registers it under its class
// name (DiagnoseSensorWorkflow, CheckPowerActivity, ...), so there is no list to keep up to date.
builder.Services.AddDaprWorkflow();
// One exception handler maps a failed workflow call to the error body (see WorkflowErrorHandler).
builder.Services.AddExceptionHandler<WorkflowErrorHandler>();
builder.Services.AddProblemDetails();

var app = builder.Build();
app.UseExceptionHandler();

app.MapPost("/diagnostics", async Task<IResult> (DiagnosticsRequest? request, DaprWorkflowClient workflowClient) =>
{
    var runId = string.IsNullOrEmpty(request?.RunId) ? $"diag-{Guid.NewGuid().ToString("N")[..8]}" : request.RunId;
    var sensorId = string.IsNullOrEmpty(request?.SensorId) ? "node-a1" : request.SensorId;
    if (!Validation.IsValidId(runId) || !Validation.IsValidId(sensorId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }
    // The run ID becomes the workflow instance ID. The call returns as soon as the sidecar has
    // scheduled the workflow; the workflow itself runs in the background.
    await workflowClient.ScheduleNewWorkflowAsync(nameof(DiagnoseSensorWorkflow), runId, new DiagnosticsInput(runId, sensorId));
    return TypedResults.Json(new DiagnosticsStarted(runId), statusCode: StatusCodes.Status202Accepted);
});

app.MapGet("/diagnostics/{runId}", async Task<IResult> (string runId, DaprWorkflowClient workflowClient) =>
{
    if (!Validation.IsValidId(runId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }
    // The sidecar reads the workflow's state from the state store.
    var state = await workflowClient.GetWorkflowStateAsync(runId);
    if (!state.Exists)
    {
        return TypedResults.NotFound(new ErrorBody("DIAGNOSTICS_NOT_FOUND"));
    }
    // In-between statuses show as RUNNING, so the learner only sees five statuses.
    var status = state.RuntimeStatus switch
    {
        WorkflowRuntimeStatus.Pending or WorkflowRuntimeStatus.ContinuedAsNew or WorkflowRuntimeStatus.Stalled => "RUNNING",
        var other => other.ToString().ToUpperInvariant(),
    };
    return TypedResults.Ok(new WorkflowView<JsonElement?>(runId, status, state.ReadOutputAs<JsonElement?>()));
});

app.Run();
