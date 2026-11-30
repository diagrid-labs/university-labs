package io.diagrid.university.actors.operations;

// The component order is the JSON key order.
record FrenzyResult(String mode, int expected, int actual, long durationMs) {
}
