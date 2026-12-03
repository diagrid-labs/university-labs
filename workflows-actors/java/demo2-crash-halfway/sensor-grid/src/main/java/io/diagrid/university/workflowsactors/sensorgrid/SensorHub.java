package io.diagrid.university.workflowsactors.sensorgrid;

import io.dapr.actors.ActorMethod;
import io.dapr.actors.ActorType;
import java.util.List;
import reactor.core.publisher.Mono;

// A hub rolls firmware out to its three nodes. Like HullSensor, the interface is public and the
// returns attribute tells the proxy what the Mono carries.
@ActorType(name = "SensorHub")
public interface SensorHub {

    // One node of a hub and the firmware it runs.
    record SensorFirmware(String sensorId, String firmware) {
    }

    // What a finished rollout answers: the version and what each node runs. The component order is
    // the JSON key order.
    record RolloutResult(String hubId, String version, List<SensorFirmware> sensors) {
    }

    // What a hub reports: the firmware of each of its nodes.
    record HubView(String hubId, List<SensorFirmware> sensors) {
    }

    @ActorMethod(returns = RolloutResult.class)
    Mono<RolloutResult> rolloutFirmware(String version);

    @ActorMethod(returns = HubView.class)
    Mono<HubView> getFirmware();
}
