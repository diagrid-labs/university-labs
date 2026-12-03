package io.diagrid.university.workflowsactors.engineering;

import io.dapr.actors.ActorId;
import io.dapr.actors.client.ActorClient;
import io.dapr.actors.client.ActorProxyBuilder;

// How this app reaches the actors in sensor-grid. The proxy goes through engineering's own
// sidecar, which finds the HullSensor type through the placement service. No actor class is
// registered here: this app hosts no actors.
class SensorGridClient {

    private final ActorClient actorClient;

    SensorGridClient(ActorClient actorClient) {
        this.actorClient = actorClient;
    }

    HullSensor hullSensor(String sensorId) {
        return new ActorProxyBuilder<>(HullSensor.class, actorClient).build(new ActorId(sensorId));
    }
}
