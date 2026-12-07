package io.diagrid.university.workflowsactors.sensorgrid;

import io.dapr.actors.ActorId;
import io.dapr.actors.runtime.AbstractActor;
import io.dapr.actors.runtime.ActorRuntimeContext;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.Locale;
import java.util.Optional;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import reactor.core.publisher.Mono;
import reactor.core.scheduler.Schedulers;
import tools.jackson.databind.json.JsonMapper;

// One HullSensor actor exists per sensor ID: node-a1 and node-a2 are two actors, each with its
// own state. Nothing in the app creates them. Dapr activates an actor the first time it is called,
// and runs at most one call per actor at a time (a "turn").
// Actor methods return a Mono and are never blocked on: the SDK subscribes to the chain.
public class HullSensorActor extends AbstractActor implements HullSensor {

    private static final Logger log = LoggerFactory.getLogger(HullSensorActor.class);

    // Over this temperature a sensor needs a repair. Exactly 80.0 is still fine.
    private static final double HULL_TEMP_LIMIT_C = 80.0;

    private static final JsonMapper JSON = JsonMapper.builder().build();
    private static final HttpClient HTTP = HttpClient.newHttpClient();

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
        return readings().zipWith(mode()).zipWith(repairs()).flatMap(t -> {
            int total = t.getT1().getT1() + 1;
            String mode = t.getT1().getT2();
            int repairs = t.getT2();
            String reading = String.format(Locale.ROOT, "%.1f", hullTempC);

            Mono<SensorView> turn;
            if (hullTempC <= HULL_TEMP_LIMIT_C) {
                // One decimal, in every language: 42.0, not 42. Locale.ROOT keeps the dot.
                turn = Mono.fromSupplier(() -> {
                    log.info("sensor-grid HullSensor {} reading {}, readings {}", getId(), reading, total);
                    return view(hullTempC, total, mode, repairs, null);
                });
            } else if (!mode.equals("active")) {
                // A repair is already under way: record the reading, start nothing.
                turn = Mono.fromSupplier(() -> {
                    log.info("sensor-grid HullSensor {} reading {} over limit, repair already under way",
                            getId(), reading);
                    return view(hullTempC, total, mode, repairs, null);
                });
            } else {
                // The repair ID is built from the sensor ID and the repair count, not from a
                // random value. If this turn fails after engineering started the workflow, the
                // count was never saved, so the retry asks for the same ID, and engineering
                // answers that it already runs. That counts as started, so no second repair.
                String repairId = "repair-" + getId() + "-" + (repairs + 1);
                // The workflow is started BEFORE the state changes. If engineering can't be
                // reached the Mono errors, the turn fails and nothing is saved: the sensor stays
                // active and the next hot reading tries again. The other way round, a sensor
                // could sit in maintenance with no repair behind it, and nothing would ever
                // bring it back.
                turn = startRepair(repairId)
                        .then(getActorStateManager().set("mode", "maintenance"))
                        .then(getActorStateManager().set("repairs", repairs + 1))
                        .then(Mono.fromSupplier(() -> {
                            log.info("sensor-grid HullSensor {} reading {} over limit, repair {} started",
                                    getId(), reading, repairId);
                            return view(hullTempC, total, "maintenance", repairs + 1, repairId);
                        }));
            }

            // The SDK saves the state when the method's Mono completes, so there is no save call here.
            return getActorStateManager().set("lastReading", hullTempC)
                    .then(getActorStateManager().set("readings", total))
                    .then(turn);
        });
    }

    @Override
    public Mono<SensorView> getStatus() {
        // A sensor that never reported has no state yet. Reading it doesn't create any: the state
        // manager has no default value, so ask whether the key exists first.
        return lastReading().zipWith(readings()).zipWith(mode()).zipWith(repairs())
                .map(t -> view(t.getT1().getT1().getT1().orElse(null), t.getT1().getT1().getT2(),
                        t.getT1().getT2(), t.getT2(), null));
    }

    // Called by RestoreSensorActivity in engineering when the repair ends. It sets the same
    // values every time, so a retried call is harmless.
    @Override
    public Mono<Void> completeRepair(String result) {
        return getActorStateManager().set("mode", "active")
                .then(getActorStateManager().set("lastRepairResult", result))
                .then(Mono.fromRunnable(() -> log.info(
                        "sensor-grid HullSensor {} repair finished with {}, mode active", getId(), result)));
    }

    private SensorView view(Double lastReading, int readings, String mode, int repairs, String repairId) {
        return new SensorView(getId().toString(), lastReading, readings, mode, repairs, repairId);
    }

    // Starts the HullRepairWorkflow in engineering through service invocation: a request to this
    // app's own sidecar, with the target app's ID in the dapr-app-id header. The sidecar finds
    // engineering and forwards the POST to its /repairs endpoint. The HTTP client blocks, so it
    // runs on the scheduler meant for blocking calls, and never on the actor's own thread.
    private Mono<Void> startRepair(String repairId) {
        return Mono.fromCallable(() -> {
            String port = Optional.ofNullable(System.getenv("DAPR_HTTP_PORT")).orElse("3500");
            HttpRequest request = HttpRequest.newBuilder(URI.create("http://localhost:" + port + "/repairs"))
                    .header("dapr-app-id", "engineering")
                    .header("Content-Type", "application/json")
                    .timeout(Duration.ofSeconds(10))
                    .POST(HttpRequest.BodyPublishers.ofString(JSON.writeValueAsString(
                            new RepairRequest(repairId, getId().toString()))))
                    .build();
            HttpResponse<String> response = HTTP.send(request, HttpResponse.BodyHandlers.ofString());
            // 202 means the repair started. 409 REPAIR_ALREADY_EXISTS means this ID already runs,
            // which also counts as started. Anything else is a failure, and fails the turn.
            boolean alreadyRunning = response.statusCode() == 409
                    && response.body().contains("REPAIR_ALREADY_EXISTS");
            if (response.statusCode() / 100 != 2 && !alreadyRunning) {
                throw new IOException("starting " + repairId + " answered " + response.statusCode()
                        + ": " + response.body());
            }
            return response;
        }).subscribeOn(Schedulers.boundedElastic()).then();
    }

    // The body of the request to engineering. The component order is the JSON key order.
    private record RepairRequest(String repairId, String sensorId) {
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

    // Reads "mode": active until a repair starts.
    private Mono<String> mode() {
        return getActorStateManager().contains("mode")
                .flatMap(found -> found ? getActorStateManager().get("mode", String.class) : Mono.just("active"));
    }

    // Reads "repairs", the number of repairs started for this sensor.
    private Mono<Integer> repairs() {
        return getActorStateManager().contains("repairs")
                .flatMap(found -> found ? getActorStateManager().get("repairs", Integer.class) : Mono.just(0));
    }
}
