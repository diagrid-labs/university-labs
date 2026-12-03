package io.diagrid.university.workflowsactors.sensorgrid;

import io.dapr.actors.ActorId;
import io.dapr.actors.runtime.AbstractActor;
import io.dapr.actors.runtime.ActorReminderOptions;
import io.dapr.actors.runtime.ActorRuntimeContext;
import io.dapr.actors.runtime.Remindable;
import io.dapr.utils.TypeRef;
import java.time.Duration;
import java.util.Optional;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import reactor.core.publisher.Mono;

// A workflow written by hand. One HullRepair actor exists per repair, and it runs the repair as a
// state machine: the stage in its state says where the repair is, two reminders move it forward,
// and one unregister stops the reminder that is no longer needed. You write and maintain all of
// that yourself. The same repair as a workflow (HullRepairWorkflow in the engineering app) is
// straight-line code.
//
//   start              -> CURING              (reminder CureComplete, 10 s)
//   CureComplete       -> AWAITING_INSPECTION (reminder InspectionTimeout, 300 s)
//   passInspection     -> COMPLETED, RESTORED (unregisters InspectionTimeout)
//   InspectionTimeout  -> COMPLETED, ESCALATED
//
// It works, and it survives a restart: reminders live in the Scheduler. But there is no history of
// the steps and no way to ask what the repair is waiting for, except the stage you saved.
// Actor methods return a Mono and are never blocked on: the SDK subscribes to the chain.
public class HullRepairActor extends AbstractActor implements HullRepair, Remindable<String> {

    private static final Logger log = LoggerFactory.getLogger(HullRepairActor.class);

    static final String NO_STAGE = "NONE";
    private static final String CURING = "CURING";
    private static final String AWAITING_INSPECTION = "AWAITING_INSPECTION";
    private static final String COMPLETED = "COMPLETED";

    // The reminder names. Dapr sends the name back when the reminder fires, and receiveReminder
    // uses it to pick the step to run.
    private static final String CURE_COMPLETE = "CureComplete";
    private static final String INSPECTION_TIMEOUT = "InspectionTimeout";

    private static final Duration CURE_TIME = Duration.ofSeconds(10);

    // How long a repair waits for the inspection. Both apps read INSPECTION_TIMEOUT_SECONDS (the
    // smoke test sets 5), and the default is 300 seconds.
    private static final Duration INSPECTION_WAIT = Duration.ofSeconds(inspectionTimeoutSeconds());

    private static long inspectionTimeoutSeconds() {
        try {
            long seconds = Long.parseLong(System.getenv("INSPECTION_TIMEOUT_SECONDS"));
            return seconds > 0 ? seconds : 300;
        } catch (NumberFormatException e) {
            return 300;
        }
    }

    // The runtime creates the actor by reflection (Class.getConstructor), so the class and this
    // constructor must be public. It passes in the context and the repair ID on activation.
    public HullRepairActor(ActorRuntimeContext<HullRepairActor> context, ActorId id) {
        super(context, id);
    }

    @Override
    public Mono<Void> start(String sensorId) {
        return stage().flatMap(stage -> {
            // Starting a repair that already started changes nothing.
            if (!stage.equals(NO_STAGE)) {
                return Mono.<Void>empty();
            }

            // The drone and the patch run inside this turn, so the call answers after about 2
            // seconds. Mono.delay waits without blocking a thread.
            return Mono.delay(Duration.ofSeconds(1))
                    .doOnNext(tick -> log.info("sensor-grid {} drone dispatched to {}", getId(), sensorId))
                    .then(Mono.delay(Duration.ofSeconds(1)))
                    .doOnNext(tick -> log.info("sensor-grid {} patch applied", getId()))
                    .then(getActorStateManager().set("sensorId", sensorId))
                    .then(getActorStateManager().set("stage", CURING))
                    .then(scheduleOnce(CURE_COMPLETE, CURE_TIME));
        });
    }

    // The type of the state that comes back with a reminder. The reminders here carry none.
    @Override
    public TypeRef<String> getStateType() {
        return TypeRef.STRING;
    }

    // Dapr calls this when a reminder of this actor fires. There is one method for all reminders,
    // so the reminder name says which step is due.
    @Override
    public Mono<Void> receiveReminder(String reminderName, String state, Duration dueTime, Duration period) {
        return switch (reminderName) {
            case CURE_COMPLETE -> cureComplete();
            case INSPECTION_TIMEOUT -> inspectionTimeout();
            // A reminder this state machine doesn't know, for example one left from older code.
            default -> Mono.fromRunnable(() -> log.warn("sensor-grid {} unknown reminder {}", getId(), reminderName));
        };
    }

    // Runs when the CureComplete reminder fires, 10 seconds after start.
    private Mono<Void> cureComplete() {
        return stage().flatMap(stage -> {
            if (!stage.equals(CURING)) {
                return Mono.<Void>empty();
            }

            return Mono.fromRunnable(() -> log.info("sensor-grid {} sealant cured", getId()))
                    .then(getActorStateManager().set("stage", AWAITING_INSPECTION))
                    .then(scheduleOnce(INSPECTION_TIMEOUT, INSPECTION_WAIT));
        });
    }

    @Override
    public Mono<InspectionResult> passInspection() {
        return stage().flatMap(stage -> {
            // The state machine's guard: an inspection means something only in this stage.
            if (!stage.equals(AWAITING_INSPECTION)) {
                return Mono.just(new InspectionResult(false, "NOT_AWAITING_INSPECTION"));
            }

            // The inspection came in time, so the timeout reminder must never fire.
            return unregisterReminder(INSPECTION_TIMEOUT)
                    .then(Mono.fromRunnable(() -> log.info("sensor-grid {} inspection passed", getId())))
                    .then(finish("RESTORED"))
                    .thenReturn(new InspectionResult(true, null));
        });
    }

    // Runs when the InspectionTimeout reminder fires: nobody inspected in time.
    private Mono<Void> inspectionTimeout() {
        return stage().flatMap(stage -> stage.equals(AWAITING_INSPECTION)
                ? finish("ESCALATED")
                : Mono.<Void>empty());
    }

    @Override
    public Mono<RepairView> getStatus() {
        return stage().flatMap(stage -> optional("sensorId")
                .zipWith(optional("result"))
                .map(t -> new RepairView(getId().toString(), t.getT1().orElse(""), stage, t.getT2().orElse(null))));
    }

    // The restore step runs either way, with the result of the repair. In this demo it only logs.
    private Mono<Void> finish(String result) {
        return optional("sensorId")
                .doOnNext(sensorId -> log.info("sensor-grid {} {} restored", getId(), sensorId.orElse("")))
                .then(getActorStateManager().set("stage", COMPLETED))
                .then(getActorStateManager().set("result", result));
    }

    // A reminder that fires once: a due time and no period. In this SDK a period of Duration.ZERO
    // would fire non-stop, and a missing (null) period fires once and then the job is gone.
    private Mono<Void> scheduleOnce(String reminderName, Duration due) {
        return registerReminder(reminderName, "", ActorReminderOptions.builder().setDueTime(due).build());
    }

    // The saved stage, or NONE for a repair that was never started.
    private Mono<String> stage() {
        return getActorStateManager().contains("stage")
                .flatMap(found -> found ? getActorStateManager().get("stage", String.class) : Mono.just(NO_STAGE));
    }

    // Reads a string from the actor state store: empty for a key that was never saved. A Mono
    // can't carry null, so the value travels in an Optional.
    private Mono<Optional<String>> optional(String key) {
        return getActorStateManager().contains(key)
                .flatMap(found -> found
                        ? getActorStateManager().get(key, String.class).map(Optional::of)
                        : Mono.just(Optional.<String>empty()));
    }
}
