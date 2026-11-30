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

    // Takes count crates out of the hold, unless it has fewer. Too few is a business answer, not a
    // failure, so it comes back as ok=false in the result instead of as an exception.
    @ActorMethod(returns = RemoveResult.class)
    Mono<RemoveResult> removeCrates(int count);
}
