package io.diagrid.university.actors.operations;

// The JSON body of GET /life-support/{deckId}.
record LifeSupportView(String deckId, int airChecks, int scrubberCycles) {
}
