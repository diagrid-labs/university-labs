import { AbstractActor } from "@dapr/dapr";

// The contract of a cargo hold. The app calls it through a proxy, and the actor implements it.
export interface CargoHoldApi {
  addCrates(count: number): Promise<number>;
  getCrates(): Promise<number>;
}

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
    const before = await this.crates();
    const now = before + count;
    await this.getStateManager<number>().setState("crates", now);
    console.log(`operations CargoHold ${this.holdId()} loaded ${count} crates, now ${now}`);
    return now;
  }

  // A hold that was never loaded has no saved state and starts with 0 crates.
  async getCrates(): Promise<number> {
    return await this.crates();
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
