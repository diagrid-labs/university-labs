package io.diagrid.university.actors.operations;

import io.dapr.actors.ActorMethod;
import io.dapr.actors.ActorType;
import reactor.core.publisher.Mono;

// The contract of the Quartermaster actor. There is one quartermaster, with the ID "meridian".
// The interface is public because the SDK calls its methods by reflection from its own package.
@ActorType(name = "Quartermaster")
public interface Quartermaster {

    // Moves crates from one hold to another and counts the transfer. If the from hold has too few
    // crates, ok is false and reason says why; nothing moves and nothing is counted.
    @ActorMethod(returns = TransferResult.class)
    Mono<TransferResult> transfer(TransferRequest request);

    // Returns the number of transfers that succeeded.
    @ActorMethod(returns = Integer.class)
    Mono<Integer> getTransfers();
}
