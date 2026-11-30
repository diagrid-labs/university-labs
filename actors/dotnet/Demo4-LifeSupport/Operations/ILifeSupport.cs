using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;

namespace Operations;

// The contract of the LifeSupport actor. There is one LifeSupport actor per deck, such as deck-7.
// [GenerateActorClient] makes the SDK generate the typed proxy for this interface at build time.
[GenerateActorClient]
public interface ILifeSupport : IActor
{
    // Registers the AirCheck timer and the ScrubberCycle reminder, and returns the counters.
    // Calling it again replaces both registrations; it doesn't add a second one.
    Task<LifeSupportStatus> Start(CancellationToken cancellationToken = default);

    // Unregisters the timer and the reminder, and returns the counters.
    Task<LifeSupportStatus> Stop(CancellationToken cancellationToken = default);

    // Returns how often the timer and the reminder have fired.
    Task<LifeSupportStatus> GetStatus(CancellationToken cancellationToken = default);

    // The timer callback. Dapr calls it every 5 seconds while the timer is registered.
    Task<int> AirCheck(CancellationToken cancellationToken = default);

    // The reminder callback. A reminder is routed to the method with the reminder's name, so this
    // method is the ScrubberCycle reminder. Dapr calls it every 10 seconds.
    Task<int> ScrubberCycle(CancellationToken cancellationToken = default);
}
