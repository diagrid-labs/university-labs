using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Core.Client;

// How this app reaches the actors in sensor-grid. engineering hosts no actors, so there is no
// [DaprActor] class here. The proxy goes through engineering's own sidecar, which finds the
// HullSensor type through the placement service (see AddDaprActors in Program.cs).
class SensorGridClient(IActorProxyFactory proxies)
{
    public IHullSensor HullSensor(string sensorId) =>
        proxies.Create<IHullSensor>(ActorId.Create(sensorId), "HullSensor");
}
