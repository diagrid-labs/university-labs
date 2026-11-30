package io.diagrid.university.actors.operations;

// What the Quartermaster actor answers. transfers is its count of successful transfers.
record TransferResult(boolean ok, String reason, int transfers, int fromCrates, int toCrates) {
}
