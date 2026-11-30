using System.Text.Json.Serialization;
using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Options;
using Dapr.Actors.Next.Core.Client;
using Microsoft.AspNetCore.Http.HttpResults;
using Operations;

var builder = WebApplication.CreateBuilder(args);

// Hosts the actors in this app. The SDK finds every [DaprActor] class in the project (here
// CargoHoldActor and QuartermasterActor) and tells the sidecar which actor types this app runs.
// The app then opens a gRPC stream to the sidecar, and the actor calls arrive over that stream.
// That stream is why the sidecar talks to this app on its HTTP/2 port, 5402 (see appsettings.json
// and dapr.yaml).
builder.Services.AddDaprActors(options =>
{
    // Store state as plain values, without the SDK's state versioning.
    options.DisableStateMigration = true;
    // Dapr deactivates an actor that has had no calls for 15 seconds. Its state stays in the store.
    options.ActorIdleTimeout = TimeSpan.FromSeconds(15);
    // When an actor moves to another app instance, Dapr waits up to 10 seconds for its running
    // call to finish before it moves it.
    options.DrainRebalancedActors = true;
    options.DrainOngoingCallTimeout = TimeSpan.FromSeconds(10);
});

// ASP.NET reads a number sent as a string ("5") by default. The track treats a string count as
// invalid in every language, so only JSON numbers are read as numbers.
builder.Services.ConfigureHttpJsonOptions(options =>
    options.SerializerOptions.NumberHandling = JsonNumberHandling.Strict);

// One exception handler maps a failed actor call to the error body (see ActorErrorHandler).
builder.Services.AddExceptionHandler<ActorErrorHandler>();
builder.Services.AddProblemDetails();

var app = builder.Build();
app.UseExceptionHandler();

// There is one quartermaster on the ship, so its actor ID is fixed.
const string QuartermasterId = "meridian";

var holds = app.MapGroup("/holds");

holds.MapPost("/{holdId}/crates", async Task<Results<Ok<HoldView>, BadRequest<ErrorBody>>> (
    string holdId, AddCratesRequest request, IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(holdId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }
    if (!Validation.IsValidCount(request.Count))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_COUNT"));
    }

    // There is no `new CargoHoldActor()`. The proxy only names the actor type and the ID, and
    // Dapr finds (or activates) that actor and sends it the call.
    var hold = proxies.Create<ICargoHold>(ActorId.Create(holdId), "CargoHold");
    var crates = await hold.AddCrates(request.Count!.Value, cancellationToken);
    return TypedResults.Ok(new HoldView(holdId, crates));
});

holds.MapGet("/{holdId}", async Task<Results<Ok<HoldView>, BadRequest<ErrorBody>>> (
    string holdId, IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(holdId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }

    // Calling a hold that was never loaded activates it, and it starts with 0 crates.
    var hold = proxies.Create<ICargoHold>(ActorId.Create(holdId), "CargoHold");
    return TypedResults.Ok(new HoldView(holdId, await hold.GetCrates(cancellationToken)));
});

app.MapPost("/transfers", async Task<Results<Ok<TransferView>, BadRequest<ErrorBody>, Conflict<ErrorBody>>> (
    TransferBody body, IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    // The checks run in this order, the same in every language: the from ID, the to ID, the
    // count, then from = to. The first one that fails is the error.
    if (body.From is null || !Validation.IsValidId(body.From) || body.To is null || !Validation.IsValidId(body.To))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }
    if (!Validation.IsValidCount(body.Count))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_COUNT"));
    }
    if (body.From == body.To)
    {
        return TypedResults.BadRequest(new ErrorBody("SAME_HOLD"));
    }

    // The endpoint calls only the quartermaster. The quartermaster calls the holds itself.
    var quartermaster = proxies.Create<IQuartermaster>(ActorId.Create(QuartermasterId), "Quartermaster");
    var result = await quartermaster.Transfer(new TransferRequest(body.From, body.To, body.Count!.Value), cancellationToken);
    if (!result.Ok)
    {
        // A refusal is a return value, not an exception, so it is a 409 and not the 500 of the
        // error handler.
        return TypedResults.Conflict(new ErrorBody(result.Reason!));
    }
    return TypedResults.Ok(new TransferView(
        result.Transfers, new HoldView(body.From, result.FromCrates), new HoldView(body.To, result.ToCrates)));
});

app.MapGet("/quartermaster", async (IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    var quartermaster = proxies.Create<IQuartermaster>(ActorId.Create(QuartermasterId), "Quartermaster");
    return TypedResults.Ok(new QuartermasterView(await quartermaster.GetTransfers(cancellationToken)));
});

app.Run();
