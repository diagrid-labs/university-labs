namespace Operations;

// The HTTP contract and the actor method types. The property order is the JSON key order.

// What the LifeSupport actor answers: how often the timer and the reminder have fired.
public record LifeSupportStatus(int AirChecks, int ScrubberCycles);

// The response of GET /life-support/{deckId}.
public record LifeSupportView(string DeckId, int AirChecks, int ScrubberCycles);

public record ErrorBody(string Error);
