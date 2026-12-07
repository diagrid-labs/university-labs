using System.Globalization;
using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;
using Dapr.Actors.Next.Abstractions.State;
using Dapr.Actors.Next.Core.Activation;

namespace SensorGrid;

// One HullSensor actor exists per sensor ID: node-a1 and node-a2 are two actors, each with its
// own state. Nothing in the app creates them. Dapr activates an actor the first time it is
// called, and runs at most one call per actor at a time (a "turn").
[DaprActor("HullSensor")]
public sealed class HullSensorActor(ActorActivationContext context, ILogger<HullSensorActor> logger) : Actor, IHullSensor
{
    // The firmware of a sensor that never had one installed.
    private const string DefaultFirmware = "2.3";

    // The sensor ID this activation belongs to, and its state, both handed in by the runtime.
    protected override ActorId Id => context.ActorId;
    protected override IActorStateAccessor State => context.State;

    // Runs when Dapr activates this sensor: on its first call, or on the first call after it was
    // deactivated.
    protected override ValueTask OnActivateAsync(CancellationToken cancellationToken = default)
    {
        logger.LogInformation("sensor-grid HullSensor {SensorId} activated", Id);
        return ValueTask.CompletedTask;
    }

    // Runs when Dapr deactivates this sensor after it has been idle for the idle timeout (15s,
    // set in Program.cs). The state stays in the actor state store, so nothing is lost.
    protected override ValueTask OnDeactivateAsync(CancellationToken cancellationToken = default)
    {
        logger.LogInformation("sensor-grid HullSensor {SensorId} deactivated", Id);
        return ValueTask.CompletedTask;
    }

    public async Task<SensorView> RecordReading(double hullTempC, CancellationToken cancellationToken = default)
    {
        // The endpoint validates the reading, but the actor checks it too: anyone can call an
        // actor straight through the sidecar. It uses the same rule as the endpoint.
        if (!Validation.IsValidReading(hullTempC))
        {
            throw new ArgumentOutOfRangeException(nameof(hullTempC), hullTempC, "hullTempC must be from -273 to 2000");
        }

        // Reads "readings" from the actor state store, or starts at 0 for a new sensor. No other
        // call to this sensor can run in between the read and the write: that is the turn.
        var readings = await State.GetOrCreateAsync("readings", () => 0, cancellationToken);
        var total = readings.Value + 1;
        // Actors.Next saves the state when the turn ends, so there is no save call here.
        await State.SetAsync("lastReading", hullTempC, cancellationToken);
        await State.SetAsync("readings", total, cancellationToken);

        // One decimal, in every language: 42.0, not 42.
        logger.LogInformation("sensor-grid HullSensor {SensorId} reading {HullTempC}, readings {Readings}",
            Id, hullTempC.ToString("0.0", CultureInfo.InvariantCulture), total);
        var firmware = await State.TryGetAsync<string>("firmware", cancellationToken);
        return new SensorView(Id.ToString(), hullTempC, total, firmware?.Value ?? DefaultFirmware);
    }

    public async Task<SensorView> GetStatus(CancellationToken cancellationToken = default)
    {
        // A sensor that never reported has no state yet. Reading it doesn't create any.
        var readings = await State.TryGetAsync<int>("readings", cancellationToken);
        var lastReading = await State.TryGetAsync<double>("lastReading", cancellationToken);
        var firmware = await State.TryGetAsync<string>("firmware", cancellationToken);
        return new SensorView(Id.ToString(), lastReading?.Value, readings?.Value ?? 0, firmware?.Value ?? DefaultFirmware);
    }

    public async Task<string> InstallFirmware(string version, CancellationToken cancellationToken = default)
    {
        if (!Validation.IsValidVersion(version))
        {
            throw new ArgumentException("version must look like 2.4", nameof(version));
        }

        // A simulated install. It runs inside this sensor's turn, so no other call to this
        // sensor runs until it is done. If the app stops during these 3 seconds, the version is
        // not saved and the sensor still runs the old firmware.
        await Task.Delay(TimeSpan.FromSeconds(3), cancellationToken);

        // Saving the version it already has changes nothing, so a repeated install is harmless.
        // Actors.Next has no save call: it saves the state when the turn ends, just after the log
        // line below. A crash in between would lose the version, and the workflow's retry or the
        // next rollout installs it again.
        await State.SetAsync("firmware", version, cancellationToken);

        logger.LogInformation("sensor-grid HullSensor {SensorId} firmware {Version} installed", Id, version);
        return version;
    }
}
