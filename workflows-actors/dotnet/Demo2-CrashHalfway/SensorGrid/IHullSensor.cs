using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;

namespace SensorGrid;

// The contract of the HullSensor actor: the methods a caller can invoke through a proxy.
// [GenerateActorClient] makes the SDK generate the typed proxy for this interface at build time.
[GenerateActorClient]
public interface IHullSensor : IActor
{
    // Stores a hull temperature as the sensor's latest reading and returns the sensor's status.
    Task<SensorView> RecordReading(double hullTempC, CancellationToken cancellationToken = default);

    // Returns the sensor's status without changing it.
    Task<SensorView> GetStatus(CancellationToken cancellationToken = default);

    // Installs a firmware version (a simulated 3 second install) and returns the installed
    // version. Installing the version a sensor already runs is safe, so it can be repeated.
    Task<string> InstallFirmware(string version, CancellationToken cancellationToken = default);
}
