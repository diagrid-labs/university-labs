using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;

namespace SensorGrid;

// The contract of the HullSensor actor: the methods a caller can invoke through a proxy.
// [GenerateActorClient] makes the SDK generate the typed proxy for this interface at build time.
[GenerateActorClient]
public interface IHullSensor : IActor
{
    // Stores a hull temperature as the sensor's latest reading and returns the sensor's status.
    // A reading over 80.0 on an active sensor also starts a repair in engineering.
    Task<SensorView> RecordReading(double hullTempC, CancellationToken cancellationToken = default);

    // Returns the sensor's status without changing it.
    Task<SensorView> GetStatus(CancellationToken cancellationToken = default);

    // Called by engineering's RestoreSensorActivity when a repair is over: sets the sensor back to
    // active and stores the result (RESTORED or ESCALATED). Calling it twice does no harm.
    Task CompleteRepair(string result, CancellationToken cancellationToken = default);
}
