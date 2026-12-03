package io.diagrid.university.workflowsactors.sensorgrid;

// What both actor methods return, and the body of both endpoints. The component order is the
// JSON key order. A null lastReading means the sensor has never reported.
public record SensorView(String sensorId, Double lastReading, int readings) {
}
