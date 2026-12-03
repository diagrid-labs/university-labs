package io.diagrid.university.workflowsactors.engineering;

import io.dapr.actors.ActorType;
import reactor.core.publisher.Mono;

// A copy of the HullSensor interface from sensor-grid, with only the method this app calls. The
// actor type name and the method name are what travel to the sidecar, so they must match the
// actor in sensor-grid. The class that implements it lives in the other app: engineering only
// needs the contract.
@ActorType(name = "HullSensor")
public interface HullSensor {

    Mono<Void> completeRepair(String result);
}
