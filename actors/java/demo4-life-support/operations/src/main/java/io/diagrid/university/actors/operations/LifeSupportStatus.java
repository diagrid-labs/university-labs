package io.diagrid.university.actors.operations;

// What getStatus returns: how often the timer and the reminder have fired for a deck.
public record LifeSupportStatus(int airChecks, int scrubberCycles) {
}
