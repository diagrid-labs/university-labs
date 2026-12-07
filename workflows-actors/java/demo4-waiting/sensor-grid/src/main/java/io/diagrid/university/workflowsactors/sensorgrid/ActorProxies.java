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

    // There is no HullRepairActor created here. The proxy only names the actor type and the ID
    // (one actor per repair), and Dapr finds (or activates) that actor and sends it the call.
    HullRepair repair(String repairId) {
        return new ActorProxyBuilder<>(HullRepair.class, actorClient)
                .withObjectSerializer(json)
                .build(new ActorId(repairId));
    }
}
