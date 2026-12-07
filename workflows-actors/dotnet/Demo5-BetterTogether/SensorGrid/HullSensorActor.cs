using System.Globalization;
using System.Net;
using Dapr.Client;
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
    // A reading over this temperature (in degrees C) needs a repair.
    private const double HullTempLimitC = 80.0;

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
        // call to this sensor can run in between the reads and the writes: that is the turn.
        var readings = await State.GetOrCreateAsync("readings", () => 0, cancellationToken);
        var mode = await State.GetOrCreateAsync("mode", () => "active", cancellationToken);
        var repairs = await State.GetOrCreateAsync("repairs", () => 0, cancellationToken);
        var total = readings.Value + 1;
        var hot = hullTempC > HullTempLimitC;
        var reading = hullTempC.ToString("0.0", CultureInfo.InvariantCulture);
        string? repairId = null;
        var repairCount = repairs.Value;
        var currentMode = mode.Value;

        if (hot && currentMode == "active")
        {
            // The ID is made from the sensor and its repair count, not from a random value. If this
            // turn fails after engineering has started the repair, nothing below is saved, so the
            // next hot reading asks for the same ID again. engineering refuses an ID that is
            // already running (409), and StartRepair treats that as "already started".
            repairId = $"repair-{Id}-{repairCount + 1}";

            // The call to engineering comes BEFORE the state change. If it fails, it throws: the
            // turn fails and nothing is saved, so the sensor stays active and the next hot reading
            // tries again. The other way round could leave a sensor in maintenance with no repair
            // behind it, and nothing would ever set it back.
            await StartRepair(repairId, cancellationToken);

            // Same turn: no other call can reach this sensor between the start and the change, so
            // a second hot reading finds the sensor in maintenance and starts no second repair.
            currentMode = "maintenance";
            repairCount++;
            await State.SetAsync("mode", currentMode, cancellationToken);
            await State.SetAsync("repairs", repairCount, cancellationToken);
            logger.LogInformation("sensor-grid HullSensor {SensorId} reading {HullTempC} over limit, repair {RepairId} started",
                Id, reading, repairId);
        }
        else if (hot)
        {
            logger.LogInformation("sensor-grid HullSensor {SensorId} reading {HullTempC} over limit, repair already under way",
                Id, reading);
        }
        else
        {
            // One decimal, in every language: 42.0, not 42.
            logger.LogInformation("sensor-grid HullSensor {SensorId} reading {HullTempC}, readings {Readings}",
                Id, reading, total);
        }

        // Actors.Next saves the state when the turn ends, so there is no save call here.
        await State.SetAsync("lastReading", hullTempC, cancellationToken);
        await State.SetAsync("readings", total, cancellationToken);
        return new SensorView(Id.ToString(), hullTempC, total, currentMode, repairCount, repairId);
    }

    // Starts the repair workflow in engineering with service invocation: the HttpClient sends the
    // request to this app's own sidecar, which finds the app with ID "engineering" and forwards it.
    // Dapr.Client provides the client, so there is no URL or port of engineering in this app.
    private async Task StartRepair(string repairId, CancellationToken cancellationToken)
    {
        using var engineering = DaprClient.CreateInvokeHttpClient("engineering");
        // A hung call must not hold this sensor's turn forever: every other call to the sensor
        // waits behind it.
        engineering.Timeout = TimeSpan.FromSeconds(10);
        using var response = await engineering.PostAsJsonAsync("/repairs", new RepairRequest(repairId, Id.ToString()), cancellationToken);
        // 202: started. 409: this repair ID is already running, which counts as started.
        if (response.StatusCode == HttpStatusCode.Conflict)
        {
            return;
        }
        response.EnsureSuccessStatusCode();
    }

    public async Task CompleteRepair(string result, CancellationToken cancellationToken = default)
    {
        // Setting the same values again changes nothing, so the workflow may retry this call.
        await State.SetAsync("mode", "active", cancellationToken);
        await State.SetAsync("lastRepairResult", result, cancellationToken);
        logger.LogInformation("sensor-grid HullSensor {SensorId} repair finished with {Result}, mode active", Id, result);
    }

    public async Task<SensorView> GetStatus(CancellationToken cancellationToken = default)
    {
        // A sensor that never reported has no state yet. Reading it doesn't create any.
        var readings = await State.TryGetAsync<int>("readings", cancellationToken);
        var lastReading = await State.TryGetAsync<double>("lastReading", cancellationToken);
        var mode = await State.TryGetAsync<string>("mode", cancellationToken);
        var repairs = await State.TryGetAsync<int>("repairs", cancellationToken);
        return new SensorView(Id.ToString(), lastReading?.Value, readings?.Value ?? 0, mode?.Value ?? "active", repairs?.Value ?? 0);
    }
}
