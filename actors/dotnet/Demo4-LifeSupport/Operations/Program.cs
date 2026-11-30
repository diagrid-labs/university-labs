using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Options;
using Dapr.Actors.Next.Core.Client;
using Microsoft.AspNetCore.Http.HttpResults;
using Operations;

var builder = WebApplication.CreateBuilder(args);

// Hosts the actors in this app. The SDK finds every [DaprActor] class in the project (here
// LifeSupportActor) and tells the sidecar which actor types this app runs. The app then opens a
// gRPC stream to the sidecar, and the actor calls, timer callbacks and reminder callbacks arrive
// over that stream. That stream is why the sidecar talks to this app on its HTTP/2 port, 5402 (see
// appsettings.json and dapr.yaml).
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

// One exception handler maps a failed actor call to the error body (see ActorErrorHandler).
builder.Services.AddExceptionHandler<ActorErrorHandler>();
builder.Services.AddProblemDetails();

var app = builder.Build();
app.UseExceptionHandler();

var lifeSupport = app.MapGroup("/life-support");

lifeSupport.MapPost("/{deckId}/start", async Task<Results<Accepted, BadRequest<ErrorBody>>> (
    string deckId, IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(deckId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }

    // The proxy only names the actor type and the ID. Dapr activates the deck's actor, and the
    // actor registers its own timer and reminder.
    var deck = proxies.Create<ILifeSupport>(ActorId.Create(deckId), "LifeSupport");
    await deck.Start(cancellationToken);
    // 202: the work happens later, when the timer and the reminder fire.
    return TypedResults.Accepted((string?)null);
});

lifeSupport.MapPost("/{deckId}/stop", async Task<Results<NoContent, BadRequest<ErrorBody>>> (
    string deckId, IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(deckId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }

    var deck = proxies.Create<ILifeSupport>(ActorId.Create(deckId), "LifeSupport");
    await deck.Stop(cancellationToken);
    return TypedResults.NoContent();
});

lifeSupport.MapGet("/{deckId}", async Task<Results<Ok<LifeSupportView>, BadRequest<ErrorBody>>> (
    string deckId, IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(deckId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }

    // The counters are actor state, so they survive a restart of the app.
    var deck = proxies.Create<ILifeSupport>(ActorId.Create(deckId), "LifeSupport");
    var status = await deck.GetStatus(cancellationToken);
    return TypedResults.Ok(new LifeSupportView(deckId, status.AirChecks, status.ScrubberCycles));
});

app.Run();
