package io.diagrid.university.actors.operations;

import io.dapr.actors.ActorId;
import io.dapr.actors.runtime.AbstractActor;
import io.dapr.actors.runtime.ActorRuntimeContext;
import io.dapr.actors.runtime.Remindable;
import io.dapr.utils.TypeRef;
import java.time.Duration;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import reactor.core.publisher.Mono;

// Keeps the air breathable on one deck. It runs two kinds of scheduled work:
//
// - AirCheck is a timer. A timer lives in the memory of the active actor. It is gone when the actor
//   is deactivated or the app stops, and nothing brings it back.
// - ScrubberCycle is a reminder. A reminder is a job in the Dapr Scheduler, the same service that
//   runs the Jobs API and Dapr Workflow. It outlives the app: after a restart the Scheduler fires it
//   again, and Dapr activates the actor to receive it.
//
// Use a timer for work that only matters while the actor is active. Use a reminder for work that
// must happen even if the app restarts.
// Actor methods return a Mono and are never blocked on: the SDK subscribes to the chain.
public class LifeSupportActor extends AbstractActor implements LifeSupport, Remindable<String> {

    private static final Logger log = LoggerFactory.getLogger(LifeSupportActor.class);

    public LifeSupportActor(ActorRuntimeContext<LifeSupportActor> context, ActorId id) {
        super(context, id);
    }

    @Override
    public Mono<Void> start() {
        // The timer: first fires after 5 seconds, then every 5 seconds. Dapr calls the method
        // named in the second argument, airCheck. The sidecar keeps the timer for this activation
        // only. Each firing counts as activity, so the actor isn't deactivated while the timer
        // runs. Registering a timer with the same name again replaces it.
        Mono<String> airCheck = registerActorTimer(
                "AirCheck", "airCheck", "", Duration.ofSeconds(5), Duration.ofSeconds(5));

        // The reminder: first fires after 10 seconds, then every 10 seconds. It is stored as a
        // job in the Scheduler (dapr scheduler list shows actor/LifeSupport/deck-7/ScrubberCycle).
        // Dapr calls receiveReminder with the reminder's name. Registering a reminder with the
        // same name again replaces it, so calling start twice doesn't add a second one.
        Mono<Void> scrubberCycle = registerReminder(
                "ScrubberCycle", "", Duration.ofSeconds(10), Duration.ofSeconds(10));

        return airCheck.then(scrubberCycle);
    }

    @Override
    public Mono<Void> stop() {
        // Unregisters both. Without this, the reminder would keep firing, even across restarts.
        return unregisterTimer("AirCheck").then(unregisterReminder("ScrubberCycle"));
    }

    @Override
    public Mono<LifeSupportStatus> getStatus() {
        return count("airChecks").zipWith(count("scrubberCycles"))
                .map(counts -> new LifeSupportStatus(counts.getT1(), counts.getT2()));
    }

    // The timer callback: Dapr finds this method by the name given to registerActorTimer (it is on the interface).
    // A timer callback is a turn like any other call: no other call to this deck runs at the same
    // time.
    @Override
    public Mono<Void> airCheck() {
        return increment("airChecks")
                .doOnNext(count -> log.info("operations LifeSupport {} air check {} (timer)", getId(), count))
                .then();
    }

    // The reminder callback. Every reminder of this actor arrives here, so check the name.
    @Override
    public Mono<Void> receiveReminder(String reminderName, String state, Duration dueTime, Duration period) {
        if (!"ScrubberCycle".equals(reminderName)) {
            return Mono.empty();
        }
        return increment("scrubberCycles")
                .doOnNext(count -> log.info("operations LifeSupport {} scrubber cycle {} (reminder)", getId(), count))
                .then();
    }

    // Tells the SDK how to read the state a reminder was registered with.
    @Override
    public TypeRef<String> getStateType() {
        return TypeRef.STRING;
    }

    // Reads a counter from the actor state store, or 0 if it was never written.
    private Mono<Integer> count(String key) {
        return getActorStateManager().contains(key)
                .flatMap(found -> found ? getActorStateManager().get(key, Integer.class) : Mono.just(0));
    }

    // Adds one to a counter. The SDK saves the state when the method's Mono completes, so there
    // is no save call here.
    private Mono<Integer> increment(String key) {
        return count(key).flatMap(current -> {
            int next = current + 1;
            return getActorStateManager().set(key, next).thenReturn(next);
        });
    }
}
