using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;
using Dapr.Actors.Next.Abstractions.State;
using Dapr.Actors.Next.Core.Activation;
using Dapr.Actors.Next.Core.Client;

namespace Operations;

// The quartermaster moves crates between holds. It is an actor too, so it calls the holds the
// same way the endpoints do: through a proxy. The proxy factory comes in through the constructor.
[DaprActor("Quartermaster")]
public sealed class QuartermasterActor(
    ActorActivationContext context, IActorProxyFactory proxies, ILogger<QuartermasterActor> logger)
    : Actor, IQuartermaster
{
    protected override ActorId Id => context.ActorId;
    protected override IActorStateAccessor State => context.State;

    public async Task<TransferResult> Transfer(TransferRequest request, CancellationToken cancellationToken = default)
    {
        // Actor-to-actor calls: proxies to two other actors. Each call goes through the sidecar,
        // which routes it to the hold's actor (on this app instance or another one), and each
        // hold runs it as one of its own turns. This turn of the quartermaster waits meanwhile, so
        // concurrent transfers run one at a time.
        var from = proxies.Create<ICargoHold>(ActorId.Create(request.From), "CargoHold");
        var to = proxies.Create<ICargoHold>(ActorId.Create(request.To), "CargoHold");

        // No calling back: the quartermaster calls the holds, and a hold never calls the
        // quartermaster. This turn is still running while the hold works, and without reentrancy
        // (which these demos don't use) a call back into the quartermaster would wait for this
        // turn to end, while this turn waits for the hold: a deadlock.
        var removed = await from.RemoveCrates(request.Count, cancellationToken);
        var transfers = await State.GetOrCreateAsync("transfers", () => 0, cancellationToken);
        if (!removed.Ok)
        {
            // The hold refused. Stop here: nothing was taken, so nothing is added and the
            // transfer isn't counted. The to hold wasn't called, so its count isn't known (0).
            logger.LogInformation("operations Quartermaster {QuartermasterId} refused {Count} crates from {From}: {Reason}",
                Id, request.Count, request.From, removed.Reason);
            return new TransferResult(Ok: false, Reason: removed.Reason, Transfers: transfers.Value,
                FromCrates: removed.Crates, ToCrates: 0);
        }

        // No transactions across actors. Each hold is consistent with itself, not with the other
        // hold. If this AddCrates failed after RemoveCrates succeeded, the crates would be gone:
        // nothing rolls back the remove. A process that needs to undo earlier steps
        // (compensation) belongs in Dapr Workflow, not in a chain of actor calls.
        var toCrates = await to.AddCrates(request.Count, cancellationToken);

        // Counted in the quartermaster's own state, saved when this turn ends.
        var total = transfers.Value + 1;
        await State.SetAsync("transfers", total, cancellationToken);

        logger.LogInformation("operations Quartermaster {QuartermasterId} moved {Count} crates from {From} to {To}",
            Id, request.Count, request.From, request.To);
        return new TransferResult(Ok: true, Reason: null, Transfers: total, FromCrates: removed.Crates, ToCrates: toCrates);
    }

    public async Task<int> GetTransfers(CancellationToken cancellationToken = default)
    {
        var transfers = await State.GetOrCreateAsync("transfers", () => 0, cancellationToken);
        return transfers.Value;
    }
}
