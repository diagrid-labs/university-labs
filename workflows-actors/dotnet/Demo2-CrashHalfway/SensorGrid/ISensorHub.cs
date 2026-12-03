using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;

namespace SensorGrid;

// The contract of the SensorHub actor. A hub owns three sensor nodes.
[GenerateActorClient]
public interface ISensorHub : IActor
{
    // Installs a firmware version on the hub's nodes, one after the other (about 9 seconds).
    Task<RolloutResult> RolloutFirmware(string version, CancellationToken cancellationToken = default);

    // Reads the firmware of the hub's nodes.
    Task<HubView> GetFirmware(CancellationToken cancellationToken = default);
}
