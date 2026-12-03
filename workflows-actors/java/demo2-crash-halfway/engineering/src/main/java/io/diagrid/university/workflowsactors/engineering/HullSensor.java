package io.diagrid.university.workflowsactors.engineering;

import io.dapr.actors.ActorMethod;
import io.dapr.actors.ActorType;
import reactor.core.publisher.Mono;

// A copy of the HullSensor interface from sensor-grid, with only the method this app calls. The
// actor type name and the method name are what travel to the sidecar, so they must match the
// actor in sensor-grid. The class that implements it lives in the other app: engineering only
// needs the contract. returns tells the proxy what the Mono carries (type erasure hides it).
@ActorType(name = "HullSensor")
public interface HullSensor {

    @ActorMethod(returns = String.class)
    Mono<String> installFirmware(String version);
}
