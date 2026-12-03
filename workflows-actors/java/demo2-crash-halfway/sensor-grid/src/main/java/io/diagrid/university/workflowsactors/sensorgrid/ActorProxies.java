package io.diagrid.university.workflowsactors.sensorgrid;

import io.dapr.actors.ActorId;
import io.dapr.actors.client.ActorClient;
import io.dapr.actors.client.ActorProxyBuilder;
import io.dapr.serializer.DaprObjectSerializer;
import org.springframework.stereotype.Component;

// Builds the typed proxies the controller calls actors through.
@Component
class ActorProxies {

    private final ActorClient actorClient;
    private final DaprObjectSerializer json;

    ActorProxies(ActorClient actorClient, DaprObjectSerializer json) {
        this.actorClient = actorClient;
        this.json = json;
    }

    // There is no HullSensorActor created here. The proxy only names the actor type and the ID,
    // and Dapr finds (or activates) that actor and sends it the call.
    HullSensor sensor(String sensorId) {
        return new ActorProxyBuilder<>(HullSensor.class, actorClient)
                .withObjectSerializer(json)
                .build(new ActorId(sensorId));
    }

    // The hub is an actor like the sensors: the ID picks the hub, Dapr activates it on its first call.
    SensorHub hub(String hubId) {
        return new ActorProxyBuilder<>(SensorHub.class, actorClient)
                .withObjectSerializer(json)
                .build(new ActorId(hubId));
    }
}
