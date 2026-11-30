package io.diagrid.university.actors.operations;

import io.dapr.actors.runtime.ActorRuntime;
import io.dapr.serializer.DaprObjectSerializer;
import io.dapr.serializer.DefaultObjectSerializer;
import java.time.Duration;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
class ActorRegistrations {

    // Registering the types tells the sidecar that this app hosts CargoHold and Quartermaster
    // actors. The sidecar asks for the list when the app starts, and the SDK's own controller
    // answers it.
    @Bean
    ApplicationRunner registerActors(ActorRuntime actorRuntime, DaprObjectSerializer json, ActorProxies proxies) {
        return args -> {
            // json (the starter's Jackson 3 serializer) writes the call arguments and results.
            // The state serializer is the SDK's default one on purpose: with Jackson 3 as the
            // state serializer, SDK 1.19.1 base64-wraps the values and can't read them back.
            actorRuntime.registerActor(CargoHoldActor.class, json, new DefaultObjectSerializer());

            // The runtime creates actors itself, so it can't fill in constructor parameters. The
            // factory lambda is how QuartermasterActor gets the proxies it calls the holds with:
            // it runs on each activation and passes them in.
            actorRuntime.registerActor(QuartermasterActor.class,
                    (context, id) -> new QuartermasterActor(context, id, proxies),
                    json, new DefaultObjectSerializer());

            // Dapr deactivates an actor that has had no calls for 15 seconds. Its state stays in the
            // store. When an actor moves to another app instance, Dapr waits up to 10 seconds for
            // its running call to finish before it moves it.
            actorRuntime.getConfig().setActorIdleTimeout(Duration.ofSeconds(15));
            actorRuntime.getConfig().setDrainOngoingCallTimeout(Duration.ofSeconds(10));
            actorRuntime.getConfig().setDrainBalancedActors(true);
        };
    }
}
