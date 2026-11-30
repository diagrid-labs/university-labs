using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;
using Dapr.Actors.Next.Abstractions.State;
using Dapr.Actors.Next.Core.Activation;

namespace Operations;

// One CargoHold actor exists per hold ID: hold-a and hold-b are two actors, each with its own
// state. Nothing in the app creates them. Dapr activates an actor the first time it is called,
// and runs at most one call per actor at a time (a "turn").
[DaprActor("CargoHold")]
public sealed class CargoHoldActor(ActorActivationContext context, ILogger<CargoHoldActor> logger) : Actor, ICargoHold
{
    // The hold ID this activation belongs to, and its state, both handed in by the runtime.
    protected override ActorId Id => context.ActorId;
    protected override IActorStateAccessor State => context.State;

    // Runs when Dapr activates this hold: on its first call, or on the first call after it was
    // deactivated.
    protected override ValueTask OnActivateAsync(CancellationToken cancellationToken = default)
    {
        logger.LogInformation("operations CargoHold {HoldId} activated", Id);
        return ValueTask.CompletedTask;
    }

    // Runs when Dapr deactivates this hold after it has been idle for the idle timeout (15s, set
    // in Program.cs). The state stays in the actor state store, so nothing is lost.
    protected override ValueTask OnDeactivateAsync(CancellationToken cancellationToken = default)
    {
        logger.LogInformation("operations CargoHold {HoldId} deactivated", Id);
        return ValueTask.CompletedTask;
    }

    public async Task<int> AddCrates(int count, CancellationToken cancellationToken = default)
    {
        // The endpoint validates the count, but the actor checks it too: anyone can call an actor
        // straight through the sidecar. It uses the same rule as the endpoint (1 to 1000).
        if (!Validation.IsValidCount(count))
        {
            throw new ArgumentOutOfRangeException(nameof(count), count, "count must be from 1 to 1000");
        }

        // Reads "crates" from the actor state store, or starts at 0 for a new hold. No other call
        // to this hold can run in between the read and the write: that is the turn.
        var crates = await State.GetOrCreateAsync("crates", () => 0, cancellationToken);
        var total = crates.Value + count;
        // Actors.Next saves the state when the turn ends, so there is no save call here.
        await State.SetAsync("crates", total, cancellationToken);

        // Demo 1 logs "loaded N crates, now M" here. Demo 2 doesn't: the frenzy makes 100 calls
        // and 100 log lines would bury the one line that matters (the frenzy result).
        return total;
    }

    public async Task EmptyHold(CancellationToken cancellationToken = default)
    {
        // Another call that is a turn: it can't interleave with an AddCrates. Saved at turn end.
        await State.SetAsync("crates", 0, cancellationToken);
    }

    public async Task<int> GetCrates(CancellationToken cancellationToken = default)
    {
        var crates = await State.GetOrCreateAsync("crates", () => 0, cancellationToken);
        return crates.Value;
    }
}
