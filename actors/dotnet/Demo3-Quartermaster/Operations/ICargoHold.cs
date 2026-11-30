using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;

namespace Operations;

// The contract of the CargoHold actor: the methods a caller can invoke through a proxy. In this
// demo the caller is the endpoints and the Quartermaster actor.
// [GenerateActorClient] makes the SDK generate the typed proxy for this interface at build time.
[GenerateActorClient]
public interface ICargoHold : IActor
{
    // Adds crates to the hold and returns the new total.
    Task<int> AddCrates(int count, CancellationToken cancellationToken = default);

    // Takes crates out of the hold. A hold with too few crates refuses: Ok is false and Reason is
    // INSUFFICIENT_CRATES. That is an answer, not an error, so it is returned rather than thrown.
    Task<RemoveResult> RemoveCrates(int count, CancellationToken cancellationToken = default);

    // Returns the number of crates in the hold.
    Task<int> GetCrates(CancellationToken cancellationToken = default);
}
