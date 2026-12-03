package io.diagrid.university.workflowsactors.sensorgrid;

import io.dapr.actors.ActorMethod;
import io.dapr.actors.ActorType;
import reactor.core.publisher.Mono;

// The contract callers program against. Callers only need this interface, never the class that
// implements it: the proxy turns each call into a request to the sidecar. The actor type name is
// what Dapr uses to find the actor, and the method names are the ones callers use through the proxy.
// The interface is public because the SDK calls its methods by reflection from its own package.
// The two reminder methods (CureComplete and InspectionTimeout) are not here: only Dapr calls them.
@ActorType(name = "HullRepair")
public interface HullRepair {

    // Drone and patch run inside this call, so it answers after about 2 seconds.
    Mono<Void> start(String sensorId);

    // A refusal is a return value, not an exception: the actor answers ok=false with a reason.
    @ActorMethod(returns = InspectionResult.class)
    Mono<InspectionResult> passInspection();

    @ActorMethod(returns = RepairView.class)
    Mono<RepairView> getStatus();
}
