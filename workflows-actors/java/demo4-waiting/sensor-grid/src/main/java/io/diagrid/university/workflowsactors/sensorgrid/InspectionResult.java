package io.diagrid.university.workflowsactors.sensorgrid;

// What passInspection returns. reason is null when the inspection was accepted.
public record InspectionResult(boolean ok, String reason) {
}
