package io.diagrid.university.actors.operations;

// What a CargoHold answers to removeCrates. crates is the count after the call; on a refusal it
// is unchanged and reason says why. The component order is the JSON key order.
record RemoveResult(boolean ok, int crates, String reason) {
}
