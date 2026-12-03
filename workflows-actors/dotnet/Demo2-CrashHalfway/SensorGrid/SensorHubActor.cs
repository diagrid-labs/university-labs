using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Core.Client;
using Dapr.Actors.Next.Abstractions.Attributes;
using Dapr.Actors.Next.Abstractions.State;
using Dapr.Actors.Next.Core.Activation;

namespace SensorGrid;

// A hub actor orchestrates a firmware rollout over its three nodes.
//
// This is a hand-made orchestrator, and it has no checkpoint: the position in the loop lives only
// in memory. If the app crashes after the first node, nothing remembers that the rollout was
// running, and nothing finishes it. The workflow in the engineering app does the same rollout
// with a checkpoint after every step.
[DaprActor("SensorHub")]
public sealed class SensorHubActor(ActorActivationContext context, IActorProxyFactory proxies) : Actor, ISensorHub
{
    // The nodes of every hub are fixed in code.
    private static readonly string[] Nodes = ["node-a1", "node-a2", "node-a3"];

    protected override ActorId Id => context.ActorId;
    protected override IActorStateAccessor State => context.State;

    public async Task<RolloutResult> RolloutFirmware(string version, CancellationToken cancellationToken = default)
    {
        // One call after the other. Each call is a turn of another actor and takes 3 seconds.
        foreach (var node in Nodes)
        {
            await Sensor(node).InstallFirmware(version, cancellationToken);
        }

        // The hub counts its finished rollouts in its own state. A crash before this line
        // leaves no trace of the rollout at all.
        var rollouts = await State.GetOrCreateAsync("rollouts", () => 0, cancellationToken);
        await State.SetAsync("rollouts", rollouts.Value + 1, cancellationToken);

        return new RolloutResult(Id.ToString(), version, await ReadFirmware(cancellationToken));
    }

    public async Task<HubView> GetFirmware(CancellationToken cancellationToken = default) =>
        new(Id.ToString(), await ReadFirmware(cancellationToken));

    private async Task<IReadOnlyList<SensorFirmware>> ReadFirmware(CancellationToken cancellationToken)
    {
        var sensors = new List<SensorFirmware>();
        foreach (var node in Nodes)
        {
            var status = await Sensor(node).GetStatus(cancellationToken);
            sensors.Add(new SensorFirmware(node, status.Firmware));
        }
        return sensors;
    }

    // An actor calls another actor through a proxy, the same way the endpoints do.
    private IHullSensor Sensor(string nodeId) => proxies.Create<IHullSensor>(ActorId.Create(nodeId), "HullSensor");
}
