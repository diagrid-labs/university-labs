package io.diagrid.university.actors.operations;

import io.dapr.actors.ActorId;
import io.dapr.actors.client.ActorClient;
import io.dapr.actors.client.ActorProxyBuilder;
import io.dapr.serializer.DaprObjectSerializer;
import org.springframework.stereotype.Component;

// Builds the typed proxies the controllers call actors through.
@Component
class ActorProxies {

    private final ActorClient actorClient;
    private final DaprObjectSerializer json;

    ActorProxies(ActorClient actorClient, DaprObjectSerializer json) {
        this.actorClient = actorClient;
        this.json = json;
    }

    // There is no LifeSupportActor created here. The proxy only names the actor type and the ID,
    // and Dapr finds (or activates) that actor and sends it the call.
    LifeSupport deck(String deckId) {
        return new ActorProxyBuilder<>(LifeSupport.class, actorClient)
                .withObjectSerializer(json)
                .build(new ActorId(deckId));
    }
}
