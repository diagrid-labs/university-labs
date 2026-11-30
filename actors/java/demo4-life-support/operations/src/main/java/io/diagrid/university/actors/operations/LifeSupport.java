package io.diagrid.university.actors.operations;

import io.dapr.actors.ActorMethod;
import io.dapr.actors.ActorType;
import reactor.core.publisher.Mono;

// The contract callers program against. start registers the deck's timer and reminder, stop
// unregisters both, and getStatus reads the two counters.
// The interface is public because the SDK calls its methods by reflection from its own package.
@ActorType(name = "LifeSupport")
public interface LifeSupport {

    Mono<Void> start();

    Mono<Void> stop();

    @ActorMethod(returns = LifeSupportStatus.class)
    Mono<LifeSupportStatus> getStatus();

    // The AirCheck timer's callback. The SDK looks a timer callback up among the interface's
    // methods, so it has to be declared here even though only the timer calls it.
    Mono<Void> airCheck();
}
