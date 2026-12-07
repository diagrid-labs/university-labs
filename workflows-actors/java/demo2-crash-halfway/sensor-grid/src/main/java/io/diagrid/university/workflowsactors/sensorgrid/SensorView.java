package io.diagrid.university.workflowsactors.sensorgrid;

// What both HullSensor query methods return, and the body of both sensor endpoints. The component
// order is the JSON key order. A null lastReading means the sensor has never reported. Firmware
// is "2.3" until a rollout installs another version.
public record SensorView(String sensorId, Double lastReading, int readings, String firmware) {
}
