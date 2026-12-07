using System.Text.Json;
using System.Text.Json.Serialization;
using Dapr.Actors.Next.Abstractions.Options;
using Dapr.Workflow;

var builder = WebApplication.CreateBuilder(args);
// Adds the workflow runtime, which connects to the sidecar and runs the workflow and activity
// code it is sent, and a DaprWorkflowClient that starts and inspects workflows. The SDK finds
// every Workflow and WorkflowActivity class in the project and registers it under its class
// name (FirmwareRolloutWorkflow, InstallFirmwareActivity), so there is no list to keep up to date.
builder.Services.AddDaprWorkflow();
// Adds the actor client, so activities can call actors in other apps. This app hosts no actors.
builder.Services.AddDaprActors();
builder.Services.AddSingleton<SensorGridClient>();

// A string version is the only valid one: a JSON number such as 2.4 is not read as "2.4".
builder.Services.ConfigureHttpJsonOptions(options =>
    options.SerializerOptions.NumberHandling = JsonNumberHandling.Strict);
// One exception handler maps a failed workflow call to the error body (see WorkflowErrorHandler).
builder.Services.AddExceptionHandler<WorkflowErrorHandler>();
builder.Services.AddProblemDetails();

var app = builder.Build();
app.UseExceptionHandler();

// The three nodes of the hub, fixed like in sensor-grid.
string[] sensors = ["node-a1", "node-a2", "node-a3"];

// A rollout without a version installs 2.4.
const string DefaultVersion = "2.4";

app.MapPost("/rollouts", async Task<IResult> (RolloutStartRequest? request, DaprWorkflowClient workflowClient) =>
{
    var rolloutId = string.IsNullOrEmpty(request?.RolloutId) ? $"rollout-{Guid.NewGuid().ToString("N")[..8]}" : request.RolloutId;
    if (!Validation.IsValidId(rolloutId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }
    var version = request?.Version ?? DefaultVersion;
    if (!Validation.IsValidVersion(version))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_VERSION"));
    }

    // The rollout ID becomes the workflow instance ID. The call returns as soon as the sidecar
    // has scheduled the workflow; the workflow itself runs in the background.
    await workflowClient.ScheduleNewWorkflowAsync(nameof(FirmwareRolloutWorkflow), rolloutId,
        new RolloutInput(rolloutId, version, sensors));
    return TypedResults.Json(new RolloutStarted(rolloutId), statusCode: StatusCodes.Status202Accepted);
});

app.MapGet("/rollouts/{rolloutId}", async Task<IResult> (string rolloutId, DaprWorkflowClient workflowClient) =>
{
    if (!Validation.IsValidId(rolloutId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }
    // The sidecar reads the workflow's state from the state store.
    var state = await workflowClient.GetWorkflowStateAsync(rolloutId);
    if (!state.Exists)
    {
        return TypedResults.NotFound(new ErrorBody("ROLLOUT_NOT_FOUND"));
    }
    // In-between statuses show as RUNNING, so the learner only sees five statuses.
    var status = state.RuntimeStatus switch
    {
        WorkflowRuntimeStatus.Pending or WorkflowRuntimeStatus.ContinuedAsNew or WorkflowRuntimeStatus.Stalled => "RUNNING",
        var other => other.ToString().ToUpperInvariant(),
    };
    return TypedResults.Ok(new WorkflowView<JsonElement?>(rolloutId, status, state.ReadOutputAs<JsonElement?>()));
});

app.Run();
