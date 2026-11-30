using Dapr.Actors.Next.Abstractions;
using Dapr.Actors.Next.Abstractions.Attributes;
using Dapr.Actors.Next.Abstractions.State;
using Dapr.Actors.Next.Core.Activation;
using Dapr.Actors.Next.Core.Timers;

namespace Operations;

// Keeps the air breathable on one deck. It runs two kinds of scheduled work:
//
// - AirCheck is a timer. A timer lives in the memory of the active actor. It is gone when the actor
//   is deactivated or the app stops, and nothing brings it back.
// - ScrubberCycle is a reminder. A reminder is a job in the Dapr Scheduler, the same service that
//   runs the Jobs API and Dapr Workflow. It outlives the app: after a restart the Scheduler fires it
//   again, and Dapr activates the actor to receive it.
//
// Use a timer for work that only matters while the actor is active. Use a reminder for work that
// must happen even if the app restarts.
[DaprActor("LifeSupport")]
public sealed class LifeSupportActor(
    ActorActivationContext context,
    IActorTimerScheduler timers,
    IActorReminderScheduler reminders,
    ILogger<LifeSupportActor> logger) : Actor, ILifeSupport
{
    private const string ActorType = "LifeSupport";

    // The deck ID this activation belongs to, and its state, both handed in by the runtime.
    protected override ActorId Id => context.ActorId;
    protected override IActorStateAccessor State => context.State;

    public async Task<LifeSupportStatus> Start(CancellationToken cancellationToken = default)
    {
        // The timer: first fires after 5 seconds, then every 5 seconds. Dapr calls the method
        // named in operationName, AirCheck. The sidecar keeps the timer for this activation only.
        // Each firing counts as activity, so the actor isn't deactivated while the timer runs.
        // Registering a timer with the same name again replaces it.
        await timers.ScheduleAsync(
            ActorType, Id, nameof(AirCheck),
            dueTime: TimeSpan.FromSeconds(5),
            operationName: nameof(AirCheck),
            argumentsJson: string.Empty,
            period: TimeSpan.FromSeconds(5),
            cancellationToken: cancellationToken);

        // The reminder: first fires after 10 seconds, then every 10 seconds. It is stored as a
        // job in the Scheduler (dapr scheduler list shows actor/LifeSupport/deck-7/ScrubberCycle),
        // and Dapr calls the method with the reminder's name, ScrubberCycle. overwrite: true
        // replaces the reminder when start is called again, instead of failing.
        await reminders.ScheduleAsync(
            ActorType, Id, nameof(ScrubberCycle),
            dueTime: TimeSpan.FromSeconds(10),
            period: TimeSpan.FromSeconds(10),
            argumentsJson: string.Empty,
            overwrite: true,
            cancellationToken: cancellationToken);

        return await GetStatus(cancellationToken);
    }

    public async Task<LifeSupportStatus> Stop(CancellationToken cancellationToken = default)
    {
        // Unregisters both. Without this, the reminder would keep firing, even across restarts.
        await timers.CancelAsync(ActorType, Id, nameof(AirCheck), cancellationToken);
        await reminders.CancelAsync(ActorType, Id, nameof(ScrubberCycle), cancellationToken);
        return await GetStatus(cancellationToken);
    }

    public async Task<LifeSupportStatus> GetStatus(CancellationToken cancellationToken = default)
    {
        var airChecks = await State.GetOrCreateAsync("airChecks", () => 0, cancellationToken);
        var scrubberCycles = await State.GetOrCreateAsync("scrubberCycles", () => 0, cancellationToken);
        return new LifeSupportStatus(airChecks.Value, scrubberCycles.Value);
    }

    public async Task<int> AirCheck(CancellationToken cancellationToken = default)
    {
        // A timer callback is a turn like any other call: no other call to this deck runs at the
        // same time.
        var airChecks = await State.GetOrCreateAsync("airChecks", () => 0, cancellationToken);
        var count = airChecks.Value + 1;
        // Actors.Next saves the state when the turn ends, so there is no save call here.
        await State.SetAsync("airChecks", count, cancellationToken);
        logger.LogInformation("operations LifeSupport {DeckId} air check {Count} (timer)", Id, count);
        return count;
    }

    public async Task<int> ScrubberCycle(CancellationToken cancellationToken = default)
    {
        var scrubberCycles = await State.GetOrCreateAsync("scrubberCycles", () => 0, cancellationToken);
        var count = scrubberCycles.Value + 1;
        // Saved when the turn ends.
        await State.SetAsync("scrubberCycles", count, cancellationToken);
        logger.LogInformation("operations LifeSupport {DeckId} scrubber cycle {Count} (reminder)", Id, count);
        return count;
    }
}
