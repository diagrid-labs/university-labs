using System.Diagnostics;
using Dapr.Actors.Next.Abstractions.Options;
using Dapr.Client;
using Dapr.Workflow;

var builder = WebApplication.CreateBuilder(args);
// Adds the workflow runtime, which connects to the sidecar and runs the workflow and activity
// code it is sent, and a DaprWorkflowClient that starts and inspects workflows. The SDK finds
// every Workflow and WorkflowActivity class in the project and registers it under its class
// name (RecordReadingWorkflow, StoreReadingActivity), so there is no list to keep up to date.
builder.Services.AddDaprWorkflow();
// Adds the actor client, so the endpoint can call actors in other apps. This app hosts no actors.
builder.Services.AddDaprActors();
builder.Services.AddSingleton<SensorGridClient>();
// One DaprClient for the app's lifetime: it holds the gRPC connection to the sidecar. The
// StoreReadingActivity uses it to save the reading with the State API.
builder.Services.AddSingleton(new DaprClientBuilder().Build());

// One exception handler maps a failed workflow or actor call to the error body (see WorkflowErrorHandler).
builder.Services.AddExceptionHandler<WorkflowErrorHandler>();
builder.Services.AddProblemDetails();

var app = builder.Build();
app.UseExceptionHandler();

// How many readings a burst sends.
const int BurstReadings = 100;

app.MapPost("/sensors/{sensorId}/burst", async Task<IResult> (
    string sensorId, string? mode, SensorGridClient sensorGrid, DaprWorkflowClient workflowClient,
    ILogger<Program> logger, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(sensorId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }
    if (mode is not ("actor" or "workflow"))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_MODE"));
    }

    // One ID per burst, so every workflow of a burst is new and a second burst doesn't collide
    // with the first (finished workflows stay in the state store until they are purged).
    var burstId = Guid.NewGuid().ToString("N")[..8];

    // The readings go one after the other, each one finished before the next starts. That
    // measures the cost of one update, not concurrency: sending them at the same time is a
    // different question (see the dapr-actors track).
    var stopwatch = Stopwatch.StartNew();
    for (var i = 1; i <= BurstReadings; i++)
    {
        // Reading i counts from 1: 40.5, 41.0, 41.5, 42.0, 40.0, ... The 100th reading is 40.0.
        var hullTempC = 40 + (i % 5) * 0.5;

        if (mode == "actor")
        {
            // One actor call. The actor saves its state and answers.
            await sensorGrid.HullSensor(sensorId).RecordReading(hullTempC, cancellationToken);
        }
        else
        {
            // One workflow per reading. Scheduling returns at once, so the endpoint waits for
            // the workflow to complete before it sends the next reading. Each workflow keeps its
            // own history in the state store.
            var instanceId = $"reading-{burstId}-{i}";
            await workflowClient.ScheduleNewWorkflowAsync(nameof(RecordReadingWorkflow), instanceId,
                new ReadingInput(sensorId, hullTempC), null, cancellationToken);
            var state = await workflowClient.WaitForWorkflowCompletionAsync(instanceId, cancellation: cancellationToken);
            if (state.RuntimeStatus != WorkflowRuntimeStatus.Completed)
            {
                throw new InvalidOperationException($"workflow {instanceId} ended as {state.RuntimeStatus}");
            }
        }
    }
    stopwatch.Stop();

    // The duration is shown, not compared: the demo is about what each way writes and keeps.
    logger.LogInformation("engineering burst {SensorId} mode={Mode} readings={Readings} durationMs={DurationMs}",
        sensorId, mode, BurstReadings, stopwatch.ElapsedMilliseconds);
    return TypedResults.Ok(new BurstResult(mode, BurstReadings, stopwatch.ElapsedMilliseconds));
});

app.Run();
