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
    public const string InsufficientCrates = "INSUFFICIENT_CRATES";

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
        return total;
    }

    public async Task<RemoveResult> RemoveCrates(int count, CancellationToken cancellationToken = default)
    {
        // The same guard as AddCrates: a bad count is a broken caller, so it throws.
        if (!Validation.IsValidCount(count))
        {
            throw new ArgumentOutOfRangeException(nameof(count), count, "count must be from 1 to 1000");
        }

        // The check and the write are in one turn, so no other call can take the crates between
        // them: the hold never goes below 0.
        var crates = await State.GetOrCreateAsync("crates", () => 0, cancellationToken);
        if (crates.Value < count)
        {
            // Too few crates is a business answer, not a failure: return it and change nothing.
            return new RemoveResult(Ok: false, Crates: crates.Value, Reason: InsufficientCrates);
        }

        var left = crates.Value - count;
        // Saved when the turn ends.
        await State.SetAsync("crates", left, cancellationToken);
        return new RemoveResult(Ok: true, Crates: left, Reason: null);
    }

    public async Task<int> GetCrates(CancellationToken cancellationToken = default)
    {
        var crates = await State.GetOrCreateAsync("crates", () => 0, cancellationToken);
        return crates.Value;
    }
}
