using System.Text.Json.Serialization;
using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Options;
using Dapr.Actors.Next.Core.Client;
using Microsoft.AspNetCore.Http.HttpResults;
using SensorGrid;

var builder = WebApplication.CreateBuilder(args);

// Hosts the actors in this app. The SDK finds every [DaprActor] class in the project (here
// HullSensorActor) and tells the sidecar which actor types this app runs. The app then opens a
// gRPC stream to the sidecar, and the actor calls arrive over that stream. That stream is why the
// sidecar talks to this app on its HTTP/2 port, 5602 (see appsettings.json and dapr.yaml).
builder.Services.AddDaprActors(options =>
{
    // Store state as plain values, without the SDK's state versioning.
    options.DisableStateMigration = true;
    // Dapr deactivates a sensor that has had no calls for 15 seconds. Its state stays in the store.
    options.ActorIdleTimeout = TimeSpan.FromSeconds(15);
    // When an actor moves to another app instance, Dapr waits up to 10 seconds for its running
    // call to finish before it moves it.
    options.DrainRebalancedActors = true;
    options.DrainOngoingCallTimeout = TimeSpan.FromSeconds(10);
});

// ASP.NET reads a number sent as a string ("95") by default. The track treats a string reading
// as invalid in every language, so only JSON numbers are read as numbers.
builder.Services.ConfigureHttpJsonOptions(options =>
    options.SerializerOptions.NumberHandling = JsonNumberHandling.Strict);

// One exception handler maps a failed actor call to the error body (see ActorErrorHandler).
builder.Services.AddExceptionHandler<ActorErrorHandler>();
builder.Services.AddProblemDetails();

var app = builder.Build();
app.UseExceptionHandler();

var sensors = app.MapGroup("/sensors");

sensors.MapPost("/{sensorId}/readings", async Task<Results<Ok<SensorView>, BadRequest<ErrorBody>>> (
    string sensorId, ReadingRequest request, IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(sensorId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }
    if (!Validation.IsValidReading(request.HullTempC))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_READING"));
    }

    // There is no `new HullSensorActor()`. The proxy only names the actor type and the ID, and
    // Dapr finds (or activates) that actor and sends it the call.
    var sensor = proxies.Create<IHullSensor>(ActorId.Create(sensorId), "HullSensor");
    return TypedResults.Ok(await sensor.RecordReading(request.HullTempC!.Value, cancellationToken));
});

sensors.MapGet("/{sensorId}", async Task<Results<Ok<SensorView>, BadRequest<ErrorBody>>> (
    string sensorId, IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(sensorId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }

    // Calling a sensor that was never loaded activates it, and it has no reading yet.
    var sensor = proxies.Create<IHullSensor>(ActorId.Create(sensorId), "HullSensor");
    return TypedResults.Ok(await sensor.GetStatus(cancellationToken));
});

// A rollout without a version installs 2.4.
const string DefaultVersion = "2.4";

var hubs = app.MapGroup("/hubs");

// The call answers after the whole rollout, about 9 seconds: the hub installs the three nodes one
// after the other.
hubs.MapPost("/{hubId}/rollout", async Task<Results<Ok<RolloutResult>, BadRequest<ErrorBody>>> (
    string hubId, RolloutRequest request, IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(hubId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }
    var version = request.Version ?? DefaultVersion;
    if (!Validation.IsValidVersion(version))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_VERSION"));
    }

    var hub = proxies.Create<ISensorHub>(ActorId.Create(hubId), "SensorHub");
    return TypedResults.Ok(await hub.RolloutFirmware(version, cancellationToken));
});

hubs.MapGet("/{hubId}", async Task<Results<Ok<HubView>, BadRequest<ErrorBody>>> (
    string hubId, IActorProxyFactory proxies, CancellationToken cancellationToken) =>
{
    if (!Validation.IsValidId(hubId))
    {
        return TypedResults.BadRequest(new ErrorBody("INVALID_ID"));
    }

    var hub = proxies.Create<ISensorHub>(ActorId.Create(hubId), "SensorHub");
    return TypedResults.Ok(await hub.GetFirmware(cancellationToken));
});

app.Run();
