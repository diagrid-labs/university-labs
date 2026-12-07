package io.diagrid.university.workflowsactors.sensorgrid;

import com.fasterxml.jackson.annotation.JsonInclude;

// What both actor methods return, and the body of both endpoints. The component order is the
// JSON key order. A null lastReading means the sensor has never reported (it is sent as null).
// mode is active or maintenance, and repairs counts the repairs started for this sensor.
// repairId is only there when this reading started a repair: NON_NULL leaves it out otherwise,
// on this component only, so lastReading: null still reaches the caller.
public record SensorView(String sensorId, Double lastReading, int readings, String mode, int repairs,
        @JsonInclude(JsonInclude.Include.NON_NULL) String repairId) {
}
