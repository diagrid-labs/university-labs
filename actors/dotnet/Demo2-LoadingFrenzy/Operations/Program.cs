using System.Text.Json.Serialization;
using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Options;
using System.Diagnostics;
using Dapr.Client;
using Dapr.Actors.Next.Core.Client;
using Microsoft.AspNetCore.Http.HttpResults;
using Operations;

var builder = WebApplication.CreateBuilder(args);

// Hosts the actors in this app. The SDK finds every [DaprActor] class in the project (here
// CargoHoldActor) and tells the sidecar which actor types this app runs. The app then opens a gRPC
// stream to the sidecar, and the actor calls arrive over that stream. That stream is why the
// sidecar talks to this app on its HTTP/2 port, 5402 (see appsettings.json and dapr.yaml).
builder.Services.AddDaprActors(options =>
{
    // Store state as plain values, without the SDK's state versioning.
    options.DisableStateMigration = true;
    // Dapr deactivates a hold that has had no calls for 15 seconds. Its state stays in the store.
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

// The direct path of the frenzy talks to the State API with a DaprClient, with no actor involved.
builder.Services.AddDaprClient();

var app = builder.Build();
// ActorErrorHandler answers every failure. The empty lambda only satisfies the middleware, which
// needs a handler or AddProblemDetails() to start; ActorErrorHandler always handles first.
app.UseExceptionHandler(_ => { });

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

const int FrenzyCalls = 100;
const string StateStore = "statestore";

holds.MapPost("/{holdId}/frenzy", async Task<Results<Ok<FrenzyResult>, BadRequest<ErrorBody>>> (
    string holdId, string? mode, IActorProxyFactory proxies, DaprClient dapr,
    ILogger<Program> logger, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(holdId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }
    if (mode is not ("actor" or "direct"))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_MODE"));
    }

    int actual;
    long durationMs;
    var stopwatch = new Stopwatch();

    if (mode == "actor")
    {
        // The lesson: Dapr queues the calls per actor ID and runs them one at a time, so each
        // AddCrates reads and writes without another call in between. All 100 land. The price is
        // in durationMs: a single busy actor ID is a bottleneck.
        var hold = proxies.Create<ICargoHold>(ActorId.Create(holdId), "CargoHold");
        await hold.EmptyHold(cancellationToken);

        stopwatch.Start();
        await Task.WhenAll(Enumerable.Range(0, FrenzyCalls).Select(_ => hold.AddCrates(1, cancellationToken)));
        stopwatch.Stop();

        actual = await hold.GetCrates(cancellationToken);
    }
    else
    {
        // The same read-modify-write, straight against the State API: no actor, no ETag.
        var key = $"frenzy-{holdId}";
        await dapr.SaveStateAsync(StateStore, key, 0, cancellationToken: cancellationToken);

        stopwatch.Start();
        await Task.WhenAll(Enumerable.Range(0, FrenzyCalls).Select(async _ =>
        {
            var value = await dapr.GetStateAsync<int>(StateStore, key, cancellationToken: cancellationToken);
            // Stands in for the real work a handler does between its read and its write (a price
            // lookup, a validation call). Every task reads before any task writes, so the writes
            // overwrite each other and the count ends far below 100.
            await Task.Delay(20, cancellationToken);
            await dapr.SaveStateAsync(StateStore, key, value + 1, cancellationToken: cancellationToken);
        }));
        stopwatch.Stop();

        actual = await dapr.GetStateAsync<int>(StateStore, key, cancellationToken: cancellationToken);
    }

    durationMs = Math.Max(1, stopwatch.ElapsedMilliseconds);
    logger.LogInformation(
        "operations frenzy {HoldId} mode={Mode} expected={Expected} actual={Actual} durationMs={DurationMs}",
        holdId, mode, FrenzyCalls, actual, durationMs);
    return TypedResults.Ok(new FrenzyResult(mode, FrenzyCalls, actual, durationMs));
});

app.Run();
