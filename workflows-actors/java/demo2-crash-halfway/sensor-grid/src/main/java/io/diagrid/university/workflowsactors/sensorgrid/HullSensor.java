package io.diagrid.university.workflowsactors.sensorgrid;

import io.dapr.actors.ActorMethod;
import io.dapr.actors.ActorType;
import reactor.core.publisher.Mono;

// The contract callers program against. Callers only need this interface, never the class that
// implements it: the proxy turns each call into a request to the sidecar. The actor type name is
// what Dapr uses to find the actor, and the method names are the ones callers use through the proxy.
// The interface is public because the SDK calls its methods by reflection from its own package.
@ActorType(name = "HullSensor")
public interface HullSensor {

    // A Mono<SensorView> hides its SensorView from reflection (type erasure), so the proxy can't
    // tell what to read from the response. returns says it. Without it the Mono is empty.
    @ActorMethod(returns = SensorView.class)
    Mono<SensorView> recordReading(double hullTempC);

    @ActorMethod(returns = SensorView.class)
    Mono<SensorView> getStatus();

    // Installs a firmware version and returns it. The engineering app has a copy of this interface.
    @ActorMethod(returns = String.class)
    Mono<String> installFirmware(String version);
}
