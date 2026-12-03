using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;

// A copy of the part of sensor-grid's IHullSensor that this app calls. The actor itself runs in
// sensor-grid; this interface only lets the compiler generate a typed proxy for it. Dapr matches
// the actor by its type name ("HullSensor") and method name, not by the interface.
[GenerateActorClient]
public interface IHullSensor : IActor
{
    Task<string> InstallFirmware(string version, CancellationToken cancellationToken = default);
}
