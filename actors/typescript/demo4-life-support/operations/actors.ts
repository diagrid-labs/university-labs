import { AbstractActor, Temporal } from "@dapr/dapr";

// The contract of a life support actor. The app calls it through a proxy, and the actor
// implements it.
export interface LifeSupportApi {
  start(): Promise<void>;
  stop(): Promise<void>;
  getStatus(): Promise<{ airChecks: number; scrubberCycles: number }>;
}

// Keeps the air breathable on one deck. It runs two kinds of scheduled work:
//
// - AirCheck is a timer. A timer lives in the memory of the active actor. It is gone when the
//   actor is deactivated or the app stops, and nothing brings it back.
// - ScrubberCycle is a reminder. A reminder is a job in the Dapr Scheduler, the same service that
//   runs the Jobs API and Dapr Workflow. It outlives the app: after a restart the Scheduler fires
//   it again, and Dapr activates the actor to receive it.
//
// Use a timer for work that only matters while the actor is active. Use a reminder for work that
// must happen even if the app restarts.
//
// The class name is the actor type name that Dapr knows this actor by.
export class LifeSupport extends AbstractActor implements LifeSupportApi {
  async start(): Promise<void> {
    // The timer: first fires after 5 seconds, then every 5 seconds. Dapr calls the airCheck
    // method named here. The sidecar keeps the timer for this activation only. Each firing
    // counts as activity, so the actor isn't deactivated while the timer runs. Registering a
    // timer with the same name again replaces it.
    // These two registration calls take Temporal durations, unlike the runtime config in
    // app.ts, which takes Go duration strings such as "15s". The SDK turns the duration into the
    // string the sidecar expects (PT5S becomes "5s"), so keep to seconds here.
    await this.registerActorTimer(
      "AirCheck",
      "airCheck",
      Temporal.Duration.from({ seconds: 5 }),
      Temporal.Duration.from({ seconds: 5 }),
    );

    // The reminder: first fires after 10 seconds, then every 10 seconds. It is stored as a job in
    // the Scheduler (dapr scheduler list shows actor/LifeSupport/deck-7/ScrubberCycle). Dapr
    // calls receiveReminder. Registering a reminder with the same name again replaces it.
    await this.registerActorReminder(
      "ScrubberCycle",
      Temporal.Duration.from({ seconds: 10 }),
      Temporal.Duration.from({ seconds: 10 }),
    );
  }

  async stop(): Promise<void> {
    // Unregisters both. Without this, the reminder would keep firing, even across restarts.
    await this.unregisterActorTimer("AirCheck");
    await this.unregisterActorReminder("ScrubberCycle");
  }

  async getStatus(): Promise<{ airChecks: number; scrubberCycles: number }> {
    return {
      airChecks: await this.counter("airChecks"),
      scrubberCycles: await this.counter("scrubberCycles"),
    };
  }

  // The timer callback, named in registerActorTimer. It is a turn like any other call: no other
  // call to this deck runs at the same time.
  async airCheck(): Promise<void> {
    const count = (await this.counter("airChecks")) + 1;
    // The SDK saves the state when the turn ends, so there is no save call here.
    await this.getStateManager<number>().setState("airChecks", count);
    console.log(`operations LifeSupport ${this.deckId()} air check ${count} (timer)`);
  }

  // Dapr calls this for a reminder of this actor. The JS SDK passes only the reminder's payload,
  // not its name. That is fine here: ScrubberCycle is the only reminder this type registers.
  // An actor with several reminders would put the name in the payload to tell them apart.
  async receiveReminder(_payload?: unknown): Promise<void> {
    const count = (await this.counter("scrubberCycles")) + 1;
    await this.getStateManager<number>().setState("scrubberCycles", count);
    console.log(`operations LifeSupport ${this.deckId()} scrubber cycle ${count} (reminder)`);
  }

  private deckId(): string {
    return this.getActorId().getId();
  }

  // tryGetState reports a missing key; a counter that was never written is 0.
  private async counter(key: string): Promise<number> {
    const [found, value] = await this.getStateManager<number>().tryGetState(key);
    return found && value !== null ? value : 0;
  }
}
