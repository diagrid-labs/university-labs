using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;

namespace Operations;

// The contract of the Quartermaster actor. There is one quartermaster, with the ID "meridian".
[GenerateActorClient]
public interface IQuartermaster : IActor
{
    // Moves crates from one hold to another and counts the transfer. If the from hold has too few
    // crates, Ok is false and Reason says why; nothing moves and nothing is counted.
    Task<TransferResult> Transfer(TransferRequest request, CancellationToken cancellationToken = default);

    // Returns the number of transfers that succeeded.
    Task<int> GetTransfers(CancellationToken cancellationToken = default);
}
