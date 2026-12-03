using Dapr.Actors.Next.Abstractions.Options;
using Dapr.Workflow;
using Grpc.Core;

var builder = WebApplication.CreateBuilder(args);
// Adds the workflow runtime, which connects to the sidecar and runs the workflow and activity
// code it is sent, and a DaprWorkflowClient that starts and inspects workflows. The SDK finds
// every Workflow and WorkflowActivity class in the project and registers it under its class
// name (HullRepairWorkflow, DispatchDroneActivity, ...), so there is no list to keep up to date.
builder.Services.AddDaprWorkflow();
// Adds the actor client, so activities can call actors in other apps. This app hosts no actors.
builder.Services.AddDaprActors();
builder.Services.AddSingleton<SensorGridClient>();

// One exception handler maps a failed workflow call to the error body (see WorkflowErrorHandler).
builder.Services.AddExceptionHandler<WorkflowErrorHandler>();
builder.Services.AddProblemDetails();

var app = builder.Build();
app.UseExceptionHandler();

// The workflow statuses, as the learner sees them. In-between statuses show as RUNNING.
static string StatusOf(WorkflowRuntimeStatus status) => status switch
{
    WorkflowRuntimeStatus.Pending or WorkflowRuntimeStatus.ContinuedAsNew or WorkflowRuntimeStatus.Stalled => "RUNNING",
    var other => other.ToString().ToUpperInvariant(),
};

app.MapPost("/repairs", async Task<IResult> (RepairStartRequest request, DaprWorkflowClient workflowClient) =>
{
    if (!Validation.IsValidId(request.RepairId) || !Validation.IsValidId(request.SensorId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }

    // The repair ID becomes the workflow instance ID. The call returns as soon as the sidecar
    // has scheduled the workflow; the workflow itself runs in the background.
    try
    {
        await workflowClient.ScheduleNewWorkflowAsync(nameof(HullRepairWorkflow), request.RepairId!,
            new RepairInput(request.RepairId!, request.SensorId!));
    }
    catch (RpcException e) when (e.StatusCode == StatusCode.AlreadyExists)
    {
        // Dapr refuses to start a second workflow with the ID of one that is still running. The
        // HullSensor actor starts repairs with an ID it can repeat (repair-<sensorId>-<n>), and
        // reads this answer as "that repair is already started".
        return TypedResults.Json(new ErrorBody("REPAIR_ALREADY_EXISTS"), statusCode: StatusCodes.Status409Conflict);
    }
    return TypedResults.Json(new RepairAccepted(request.RepairId!), statusCode: StatusCodes.Status202Accepted);
});

app.MapGet("/repairs/{repairId}", async Task<IResult> (string repairId, DaprWorkflowClient workflowClient) =>
{
    if (!Validation.IsValidId(repairId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }
    // The sidecar reads the workflow's state from the state store.
    var state = await workflowClient.GetWorkflowStateAsync(repairId);
    if (!state.Exists)
    {
        return TypedResults.NotFound(new ErrorBody("REPAIR_NOT_FOUND"));
    }
    return TypedResults.Ok(new RepairView<System.Text.Json.JsonElement?>(
        repairId, StatusOf(state.RuntimeStatus), state.ReadCustomStatusAs<string>(), state.ReadOutputAs<System.Text.Json.JsonElement?>()));
});

app.MapPost("/repairs/{repairId}/inspection", async Task<IResult> (string repairId, DaprWorkflowClient workflowClient) =>
{
    if (!Validation.IsValidId(repairId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }
    var state = await workflowClient.GetWorkflowStateAsync(repairId);
    if (!state.Exists)
    {
        return TypedResults.NotFound(new ErrorBody("REPAIR_NOT_FOUND"));
    }
    // Only a workflow that is still running can be inspected. A finished one refuses.
    if (StatusOf(state.RuntimeStatus) != "RUNNING")
    {
        return TypedResults.Json(new ErrorBody("NOT_AWAITING_INSPECTION"), statusCode: StatusCodes.Status409Conflict);
    }

    // Raises the external event InspectionPassed on the workflow. If the workflow is still
    // curing, Dapr keeps the event until the workflow asks for it.
    await workflowClient.RaiseEventAsync(repairId, "InspectionPassed");
    return TypedResults.Json(new RepairAccepted(repairId), statusCode: StatusCodes.Status202Accepted);
});

app.Run();
