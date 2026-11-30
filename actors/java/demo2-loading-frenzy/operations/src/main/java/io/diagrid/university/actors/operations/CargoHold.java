package io.diagrid.university.actors.operations;

import io.dapr.actors.ActorMethod;
import io.dapr.actors.ActorType;
import reactor.core.publisher.Mono;

// The contract callers program against. Callers only need this interface, never the class that
// implements it: the proxy turns each call into a request to the sidecar. The actor type name is
// what Dapr uses to find the actor, and the method names are the ones callers use through the proxy.
// The interface is public because the SDK calls its methods by reflection from its own package.
@ActorType(name = "CargoHold")
public interface CargoHold {

    // A Mono<Integer> hides its Integer from reflection (type erasure), so the proxy can't tell
    // what to read from the response. returns says it. Without it the Mono is empty.
    @ActorMethod(returns = Integer.class)
    Mono<Integer> addCrates(int count);

    @ActorMethod(returns = Integer.class)
    Mono<Integer> getCrates();

    // Mono<Void> has nothing to read back, so it needs no returns.
    Mono<Void> emptyHold();
}
