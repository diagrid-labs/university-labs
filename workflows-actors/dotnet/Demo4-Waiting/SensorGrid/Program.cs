using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Options;
using Dapr.Actors.Next.Core.Client;
using Microsoft.AspNetCore.Http.HttpResults;
using SensorGrid;

var builder = WebApplication.CreateBuilder(args);

// Hosts the actors in this app. The SDK finds every [DaprActor] class in the project (here
// HullRepairActor) and tells the sidecar which actor types this app runs. The app then opens a
// gRPC stream to the sidecar, and the actor calls arrive over that stream. That stream is why the
// sidecar talks to this app on its HTTP/2 port, 5602 (see appsettings.json and dapr.yaml).
builder.Services.AddDaprActors(options =>
{
    // Store state as plain values, without the SDK's state versioning.
    options.DisableStateMigration = true;
    // Dapr deactivates an actor that has had no calls for 15 seconds. Its state stays in the store,
    // and its reminders stay in the Scheduler, which activates it again when one fires.
    options.ActorIdleTimeout = TimeSpan.FromSeconds(15);
    // When an actor moves to another app instance, Dapr waits up to 10 seconds for its running
    // call to finish before it moves it.
    options.DrainRebalancedActors = true;
    options.DrainOngoingCallTimeout = TimeSpan.FromSeconds(10);
});

// One exception handler maps a failed actor call to the error body (see ActorErrorHandler).
builder.Services.AddExceptionHandler<ActorErrorHandler>();
builder.Services.AddProblemDetails();

var app = builder.Build();
app.UseExceptionHandler();

var repairs = app.MapGroup("/actor-repairs");

repairs.MapPost("", async Task<IResult> (RepairStartRequest request, IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(request.RepairId) || !Validation.IsValidId(request.SensorId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }

    // There is no `new HullRepairActor()`. The proxy only names the actor type and the ID (one
    // actor per repair), and Dapr finds (or activates) that actor and sends it the call. The
    // call answers after the drone and the patch, about 2 seconds. The cure runs on after that.
    var repair = proxies.Create<IHullRepair>(ActorId.Create(request.RepairId!), "HullRepair");
    await repair.Start(request.SensorId!, cancellationToken);
    return TypedResults.Json(new RepairAccepted(request.RepairId!), statusCode: StatusCodes.Status202Accepted);
});

repairs.MapGet("/{repairId}", async Task<IResult> (string repairId, IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(repairId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }

    var repair = proxies.Create<IHullRepair>(ActorId.Create(repairId), "HullRepair");
    var view = await repair.GetStatus(cancellationToken);
    return view.Stage == "NONE"
        ? TypedResults.NotFound(new ErrorBody("REPAIR_NOT_FOUND"))
        : TypedResults.Ok(view);
});

repairs.MapPost("/{repairId}/inspection", async Task<IResult> (string repairId, IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(repairId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }

    var repair = proxies.Create<IHullRepair>(ActorId.Create(repairId), "HullRepair");
    var inspection = await repair.PassInspection(cancellationToken);
    // The actor answers a refusal as a value. The endpoint turns it into a 409.
    return inspection.Ok
        ? TypedResults.Json(new RepairAccepted(repairId), statusCode: StatusCodes.Status202Accepted)
        : TypedResults.Json(new ErrorBody(inspection.Reason!), statusCode: StatusCodes.Status409Conflict);
});

app.Run();
