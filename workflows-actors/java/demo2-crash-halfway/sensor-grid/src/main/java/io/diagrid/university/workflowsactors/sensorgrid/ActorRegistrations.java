package io.diagrid.university.workflowsactors.sensorgrid;

import io.dapr.actors.runtime.ActorRuntime;
import io.dapr.serializer.DaprObjectSerializer;
import io.dapr.serializer.DefaultObjectSerializer;
import java.time.Duration;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
class ActorRegistrations {

    // Registering a type tells the sidecar that this app hosts HullSensor and SensorHub actors. The sidecar
    // asks for the list when the app starts, and the SDK's own controller answers it.
    @Bean
    ApplicationRunner registerActors(ActorRuntime actorRuntime, DaprObjectSerializer json, ActorProxies proxies) {
        return args -> {
            // json (the starter's Jackson 3 serializer) writes the call arguments and results.
            // The state serializer is the SDK's default one on purpose: with Jackson 3 as the
            // state serializer, SDK 1.19.1 base64-wraps the values and can't read them back.
            actorRuntime.registerActor(HullSensorActor.class, json, new DefaultObjectSerializer());

            // The hub calls other actors, so it needs the proxies. The runtime creates actors
            // with (context, id) by reflection; a factory creates this one itself instead.
            actorRuntime.registerActor(SensorHubActor.class,
                    (context, id) -> new SensorHubActor(context, id, proxies), json, new DefaultObjectSerializer());

            // Dapr deactivates an actor that has had no calls for 15 seconds. Its state stays in the
            // store. When an actor moves to another app instance, Dapr waits up to 10 seconds for
            // its running call to finish before it moves it.
            actorRuntime.getConfig().setActorIdleTimeout(Duration.ofSeconds(15));
            actorRuntime.getConfig().setDrainOngoingCallTimeout(Duration.ofSeconds(10));
            actorRuntime.getConfig().setDrainBalancedActors(true);
        };
    }
}
