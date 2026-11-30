package io.diagrid.university.actors.operations;

// What the controller sends the Quartermaster actor, after validation.
record TransferRequest(String from, String to, int count) {
}
