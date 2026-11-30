using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;

namespace Operations;

// The contract of the CargoHold actor: the methods a caller can invoke through a proxy.
// [GenerateActorClient] makes the SDK generate the typed proxy for this interface at build time.
[GenerateActorClient]
public interface ICargoHold : IActor
{
    // Adds crates to the hold and returns the new total.
    Task<int> AddCrates(int count, CancellationToken cancellationToken = default);

    // Returns the number of crates in the hold.
    Task<int> GetCrates(CancellationToken cancellationToken = default);

    // Sets the hold back to 0 crates. The frenzy calls it first, so every run starts from 0.
    Task EmptyHold(CancellationToken cancellationToken = default);
}
