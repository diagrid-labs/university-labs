package io.diagrid.university.workflowsactors.sensorgrid;

// What getStatus returns, and the body of GET /actor-repairs/{repairId}. The component order is
// the JSON key order. result is null until the repair is COMPLETED.
public record RepairView(String repairId, String sensorId, String stage, String result) {
}
