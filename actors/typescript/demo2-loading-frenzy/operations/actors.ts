import { AbstractActor } from "@dapr/dapr";

// The contract of a cargo hold. The app calls it through a proxy, and the actor implements it.
export interface CargoHoldApi {
  addCrates(count: number): Promise<number>;
  getCrates(): Promise<number>;
  emptyHold(): Promise<void>;
}

// The most crates one call may add, remove or transfer. app.ts imports it for its own check.
export const MAX_COUNT = 1000;

// A count is a whole number from 1 to 1000. A bad count is a broken caller, so the actor throws
// and the caller gets a failed call.
const requireValidCount = (count: number): void => {
  if (!Number.isInteger(count) || count < 1 || count > MAX_COUNT) {
    throw new Error(`count must be from 1 to ${MAX_COUNT}, got ${count}`);
  }
};

// The class name is the actor type name that Dapr knows this actor by.
export class CargoHold extends AbstractActor implements CargoHoldApi {
  // Runs when Dapr creates this hold in memory: on its first call, or on the first call after
  // it was deactivated for being idle.
  async onActivate(): Promise<void> {
    console.log(`operations CargoHold ${this.holdId()} activated`);
  }

  // Runs when Dapr removes the idle hold from memory. Its saved state stays in the state store.
  async onDeactivate(): Promise<void> {
    console.log(`operations CargoHold ${this.holdId()} deactivated`);
  }

  // Dapr runs one call at a time per hold (a turn), so two simultaneous loads can't overwrite
  // each other. The SDK saves the state when the method returns.
  async addCrates(count: number): Promise<number> {
    // The route validates the count, but the actor checks it too: anyone can call an actor
    // straight through the sidecar.
    requireValidCount(count);
    const before = await this.crates();
    const now = before + count;
    await this.getStateManager<number>().setState("crates", now);
    // No "loaded N crates" log here, unlike Demo 1: the frenzy makes 100 calls and would print
    // 100 lines. The frenzy logs one summary line instead.
    return now;
  }

  // A hold that was never loaded has no saved state and starts with 0 crates.
  async getCrates(): Promise<number> {
    return await this.crates();
  }

  // Sets the hold back to 0 crates. The frenzy calls this first so every run starts at 0.
  async emptyHold(): Promise<void> {
    await this.getStateManager<number>().setState("crates", 0);
  }

  private holdId(): string {
    return this.getActorId().getId();
  }

  // tryGetState reports a missing key; getState would throw for a hold with no state yet.
  private async crates(): Promise<number> {
    const [found, crates] = await this.getStateManager<number>().tryGetState("crates");
    return found && crates !== null ? crates : 0;
  }
}
