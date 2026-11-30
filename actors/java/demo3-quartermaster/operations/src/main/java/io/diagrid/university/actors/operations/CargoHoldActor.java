package io.diagrid.university.actors.operations;

import io.dapr.actors.ActorId;
import io.dapr.actors.runtime.AbstractActor;
import io.dapr.actors.runtime.ActorRuntimeContext;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import reactor.core.publisher.Mono;

// One CargoHold actor exists per hold ID: hold-a and hold-b are two actors, each with its own
// state. Nothing in the app creates them. Dapr activates an actor the first time it is called,
// and runs at most one call per actor at a time (a "turn").
// Actor methods return a Mono and are never blocked on: the SDK subscribes to the chain.
public class CargoHoldActor extends AbstractActor implements CargoHold {

    private static final Logger log = LoggerFactory.getLogger(CargoHoldActor.class);

    static final String INSUFFICIENT_CRATES = "INSUFFICIENT_CRATES";

    // The runtime creates the actor by reflection (Class.getConstructor), so the class and this
    // constructor must be public. It passes in the context and the hold ID on activation.
    public CargoHoldActor(ActorRuntimeContext<CargoHoldActor> context, ActorId id) {
        super(context, id);
    }

    // Runs when Dapr activates this hold: on its first call, or on the first call after it was
    // deactivated.
    @Override
    protected Mono<Void> onActivate() {
        return Mono.fromRunnable(() -> log.info("operations CargoHold {} activated", getId()));
    }

    // Runs when Dapr deactivates this hold after it has been idle for the idle timeout (15s, set
    // in ActorRegistrations). The state stays in the actor state store, so nothing is lost.
    @Override
    protected Mono<Void> onDeactivate() {
        return Mono.fromRunnable(() -> log.info("operations CargoHold {} deactivated", getId()));
    }

    @Override
    public Mono<Integer> addCrates(int count) {
        // The controller validates the count, but the actor checks it too (from 1 to 1000): anyone
        // can call an actor straight through the sidecar.
        if (count < 1 || count > Validation.MAX_COUNT) {
            return Mono.error(new IllegalArgumentException("count must be from 1 to 1000, got " + count));
        }

        // No other call to this hold can run between this read and the write: that is the turn.
        return crates().flatMap(crates -> {
            int total = crates + count;
            // The SDK saves the state when the method's Mono completes, so there is no save call here.
            return getActorStateManager().set("crates", total)
                    .thenReturn(total);
        });
    }

    @Override
    public Mono<RemoveResult> removeCrates(int count) {
        // The same guard as addCrates: a bad count is a broken caller, so it throws.
        if (count < 1 || count > Validation.MAX_COUNT) {
            return Mono.error(new IllegalArgumentException("count must be from 1 to 1000, got " + count));
        }

        // The check and the write are in one turn, so no other call can take the crates between
        // them: the hold never goes below 0.
        return crates().flatMap(crates -> {
            if (crates < count) {
                // Too few crates is a business answer, not a failure: return it and change nothing.
                return Mono.just(new RemoveResult(false, crates, INSUFFICIENT_CRATES));
            }
            int left = crates - count;
            // Saved when this method's Mono completes.
            return getActorStateManager().set("crates", left).thenReturn(new RemoveResult(true, left, null));
        });
    }

    @Override
    public Mono<Integer> getCrates() {
        return crates();
    }

    // Reads "crates" from the actor state store, or 0 for a hold that has never been loaded.
    // The state manager has no default value, so ask whether the key exists first.
    private Mono<Integer> crates() {
        return getActorStateManager().contains("crates")
                .flatMap(found -> found ? getActorStateManager().get("crates", Integer.class) : Mono.just(0));
    }
}
