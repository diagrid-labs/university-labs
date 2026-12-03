package io.diagrid.university.workflowsactors.sensorgrid;

import io.dapr.actors.ActorId;
import io.dapr.actors.runtime.AbstractActor;
import io.dapr.actors.runtime.ActorRuntimeContext;
import java.util.List;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

// A hub actor orchestrates a firmware rollout over its three nodes.
//
// This is a hand-made orchestrator, and it has no checkpoint: the position in the chain lives only
// in memory. If the app crashes after the first node, nothing remembers that the rollout was
// running, and nothing finishes it. The workflow in the engineering app does the same rollout
// with a checkpoint after every step.
public class SensorHubActor extends AbstractActor implements SensorHub {

    // The nodes of every hub are fixed in code.
    private static final List<String> NODES = List.of("node-a1", "node-a2", "node-a3");

    private final ActorProxies proxies;

    // ActorRegistrations creates the actor through a factory, so the proxies can be handed in
    // here: the runtime's own reflection only knows (context, id).
    public SensorHubActor(ActorRuntimeContext<SensorHubActor> context, ActorId id, ActorProxies proxies) {
        super(context, id);
        this.proxies = proxies;
    }

    @Override
    public Mono<RolloutResult> rolloutFirmware(String version) {
        // concatMap starts the next call only when the previous one has finished: one call after
        // the other, in order. Each call is a turn of another actor and takes 3 seconds. The chain
        // is returned, never blocked on: the SDK subscribes to it.
        return Flux.fromIterable(NODES)
                .concatMap(node -> proxies.sensor(node).installFirmware(version))
                // The hub counts its finished rollouts in its own state. A crash before this
                // step leaves no trace of the rollout at all.
                .then(Mono.defer(this::countRollout))
                .then(Mono.defer(this::readFirmware))
                .map(sensors -> new RolloutResult(getId().toString(), version, sensors));
    }

    @Override
    public Mono<HubView> getFirmware() {
        return readFirmware().map(sensors -> new HubView(getId().toString(), sensors));
    }

    private Mono<Void> countRollout() {
        return getActorStateManager().contains("rollouts")
                .flatMap(found -> found ? getActorStateManager().get("rollouts", Integer.class) : Mono.just(0))
                .flatMap(rollouts -> getActorStateManager().set("rollouts", rollouts + 1));
    }

    // An actor calls another actor through a proxy, the same way the controller does.
    private Mono<List<SensorFirmware>> readFirmware() {
        return Flux.fromIterable(NODES)
                .concatMap(node -> proxies.sensor(node).getStatus()
                        .map(status -> new SensorFirmware(node, status.firmware())))
                .collectList();
    }
}
