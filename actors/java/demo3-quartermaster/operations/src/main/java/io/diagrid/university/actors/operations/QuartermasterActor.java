package io.diagrid.university.actors.operations;

import io.dapr.actors.ActorId;
import io.dapr.actors.runtime.AbstractActor;
import io.dapr.actors.runtime.ActorRuntimeContext;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import reactor.core.publisher.Mono;

// The quartermaster moves crates between holds. It is an actor too, so it calls the holds the
// same way the controllers do: through a proxy. The proxies come in through the constructor
// (see ActorRegistrations for how the runtime is told to pass them).
public class QuartermasterActor extends AbstractActor implements Quartermaster {

    private static final Logger log = LoggerFactory.getLogger(QuartermasterActor.class);

    private final ActorProxies proxies;

    public QuartermasterActor(ActorRuntimeContext<QuartermasterActor> context, ActorId id, ActorProxies proxies) {
        super(context, id);
        this.proxies = proxies;
    }

    @Override
    public Mono<TransferResult> transfer(TransferRequest request) {
        // Actor-to-actor calls: proxies to two other actors. Each call goes through the sidecar,
        // which routes it to the hold's actor (on this app instance or another one), and each
        // hold runs it as one of its own turns. This turn of the quartermaster waits meanwhile, so
        // concurrent transfers run one at a time. The chain below is returned, never blocked on.
        CargoHold from = proxies.hold(request.from());
        CargoHold to = proxies.hold(request.to());

        // No calling back: the quartermaster calls the holds, and a hold never calls the
        // quartermaster. This turn is still running while the hold works, and without reentrancy
        // (which the Java SDK doesn't support) a call back into the quartermaster would wait for
        // this turn to end, while this turn waits for the hold: a deadlock.
        return from.removeCrates(request.count()).flatMap(removed -> transfers().flatMap(transfers -> {
            if (!removed.ok()) {
                // The hold refused. Stop here: nothing was taken, so nothing is added and the
                // transfer isn't counted. The to hold wasn't called, so its count isn't known (0).
                log.info("operations Quartermaster {} refused {} crates from {}: {}",
                        getId(), request.count(), request.from(), removed.reason());
                return Mono.just(new TransferResult(false, removed.reason(), transfers, removed.crates(), 0));
            }

            // No transactions across actors. Each hold is consistent with itself, not with the
            // other hold. If this addCrates failed after removeCrates succeeded, the crates would
            // be gone: nothing rolls back the remove. A process that needs to undo earlier steps
            // (compensation) belongs in Dapr Workflow, not in a chain of actor calls.
            return to.addCrates(request.count()).flatMap(toCrates -> {
                int total = transfers + 1;
                // Counted in the quartermaster's own state, saved when this method's Mono completes.
                return getActorStateManager().set("transfers", total).then(Mono.fromSupplier(() -> {
                    log.info("operations Quartermaster {} moved {} crates from {} to {}",
                            getId(), request.count(), request.from(), request.to());
                    return new TransferResult(true, null, total, removed.crates(), toCrates);
                }));
            });
        }));
    }

    @Override
    public Mono<Integer> getTransfers() {
        return transfers();
    }

    // Reads "transfers" from the actor state store, or 0 for a quartermaster that has never moved
    // anything. The state manager has no default value, so ask whether the key exists first.
    private Mono<Integer> transfers() {
        return getActorStateManager().contains("transfers")
                .flatMap(found -> found ? getActorStateManager().get("transfers", Integer.class) : Mono.just(0));
    }
}
