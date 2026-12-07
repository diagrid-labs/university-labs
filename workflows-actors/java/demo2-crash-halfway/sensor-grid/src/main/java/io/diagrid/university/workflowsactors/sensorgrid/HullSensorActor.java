package io.diagrid.university.workflowsactors.sensorgrid;

import io.dapr.actors.ActorId;
import io.dapr.actors.runtime.AbstractActor;
import io.dapr.actors.runtime.ActorRuntimeContext;
import java.time.Duration;
import java.util.Locale;
import java.util.Optional;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import reactor.core.publisher.Mono;

// One HullSensor actor exists per sensor ID: node-a1 and node-a2 are two actors, each with its
// own state. Nothing in the app creates them. Dapr activates an actor the first time it is called,
// and runs at most one call per actor at a time (a "turn").
// Actor methods return a Mono and are never blocked on: the SDK subscribes to the chain.
public class HullSensorActor extends AbstractActor implements HullSensor {

    // The firmware of a sensor that never had one installed.
    private static final String DEFAULT_FIRMWARE = "2.3";

    private static final Logger log = LoggerFactory.getLogger(HullSensorActor.class);

    // The runtime creates the actor by reflection (Class.getConstructor), so the class and this
    // constructor must be public. It passes in the context and the sensor ID on activation.
    public HullSensorActor(ActorRuntimeContext<HullSensorActor> context, ActorId id) {
        super(context, id);
    }

    // Runs when Dapr activates this sensor: on its first call, or on the first call after it was
    // deactivated.
    @Override
    protected Mono<Void> onActivate() {
        return Mono.fromRunnable(() -> log.info("sensor-grid HullSensor {} activated", getId()));
    }

    // Runs when Dapr deactivates this sensor after it has been idle for the idle timeout (15s, set
    // in ActorRegistrations). The state stays in the actor state store, so nothing is lost.
    @Override
    protected Mono<Void> onDeactivate() {
        return Mono.fromRunnable(() -> log.info("sensor-grid HullSensor {} deactivated", getId()));
    }

    @Override
    public Mono<SensorView> recordReading(double hullTempC) {
        // The controller validates the reading, but the actor checks it too: anyone can call an
        // actor straight through the sidecar. It uses the same rule as the controller.
        if (!Validation.isValidReading(hullTempC)) {
            return Mono.error(new IllegalArgumentException("hullTempC must be from "
                    + (int) Validation.MIN_HULL_TEMP_C + " to " + (int) Validation.MAX_HULL_TEMP_C
                    + ", got " + hullTempC));
        }

        // No other call to this sensor can run between this read and the write: that is the turn.
        return readings().flatMap(readings -> {
            int total = readings + 1;
            // The SDK saves the state when the method's Mono completes, so there is no save call here.
            return getActorStateManager().set("lastReading", hullTempC)
                    .then(getActorStateManager().set("readings", total))
                    .then(firmware())
                    .map(firmware -> {
                        // One decimal, in every language: 42.0, not 42. Locale.ROOT keeps the dot.
                        log.info("sensor-grid HullSensor {} reading {}, readings {}", getId(),
                                String.format(Locale.ROOT, "%.1f", hullTempC), total);
                        return new SensorView(getId().toString(), hullTempC, total, firmware);
                    });
        });
    }

    @Override
    public Mono<SensorView> getStatus() {
        // A sensor that never reported has no state yet. Reading it doesn't create any: the state
        // manager has no default value, so ask whether the key exists first.
        return Mono.zip(lastReading(), readings(), firmware())
                .map(t -> new SensorView(getId().toString(), t.getT1().orElse(null), t.getT2(), t.getT3()));
    }

    @Override
    public Mono<String> installFirmware(String version) {
        if (!Validation.isValidVersion(version)) {
            return Mono.error(new IllegalArgumentException("version must look like 2.4, got " + version));
        }

        // A simulated install. It runs inside this sensor's turn, so no other call to this sensor
        // runs until it is done. If the app stops during these 3 seconds, the version is not saved
        // and the sensor still runs the old firmware. Mono.delay waits without blocking a thread.
        return Mono.delay(Duration.ofSeconds(3))
                // Saving the version it already has changes nothing, so a repeated install is harmless.
                // set only caches the value; the SDK would save it when the method returns. Save it
                // now, so the log line below is only written once the version is stored.
                .then(getActorStateManager().set("firmware", version))
                .then(saveState())
                .then(Mono.fromSupplier(() -> {
                    log.info("sensor-grid HullSensor {} firmware {} installed", getId(), version);
                    return version;
                }));
    }

    // Reads "firmware" from the actor state store, or "2.3" for a sensor that never had one installed.
    private Mono<String> firmware() {
        return getActorStateManager().contains("firmware")
                .flatMap(found -> found
                        ? getActorStateManager().get("firmware", String.class)
                        : Mono.just(DEFAULT_FIRMWARE));
    }

    // Reads "lastReading" from the actor state store: empty for a sensor that has never reported.
    // A Mono can't carry null, so the value travels in an Optional.
    private Mono<Optional<Double>> lastReading() {
        return getActorStateManager().contains("lastReading")
                .flatMap(found -> found
                        ? getActorStateManager().get("lastReading", Double.class).map(Optional::of)
                        : Mono.just(Optional.<Double>empty()));
    }

    // Reads "readings" from the actor state store, or 0 for a sensor that has never reported.
    private Mono<Integer> readings() {
        return getActorStateManager().contains("readings")
                .flatMap(found -> found ? getActorStateManager().get("readings", Integer.class) : Mono.just(0));
    }
}
