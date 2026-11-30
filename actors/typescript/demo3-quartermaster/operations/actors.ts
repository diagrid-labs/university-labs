import { AbstractActor, ActorId, ActorProxyBuilder } from "@dapr/dapr";

// What the hold answers when asked to remove crates. A refusal is an answer, not an error.
export interface RemoveResult {
  ok: boolean;
  crates: number;
  reason: string | null;
}

// The contract of a cargo hold. The app and the quartermaster call it through a proxy, and the
// actor implements it.
export interface CargoHoldApi {
  addCrates(count: number): Promise<number>;
  removeCrates(count: number): Promise<RemoveResult>;
  getCrates(): Promise<number>;
}

export interface TransferRequest {
  from: string;
  to: string;
  count: number;
}

// What the quartermaster answers. `transfers` is its count of successful transfers.
export interface TransferResult {
  ok: boolean;
  reason: string | null;
  transfers: number;
  fromCrates: number;
  toCrates: number;
}

// The contract of the quartermaster.
export interface QuartermasterApi {
  // One object argument: the JS proxy spreads an array of arguments, so a single object is the
  // safe way to pass a request.
  transfer(request: TransferRequest): Promise<TransferResult>;
  getTransfers(): Promise<number>;
}

const INSUFFICIENT_CRATES = "INSUFFICIENT_CRATES";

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
    const now = (await this.crates()) + count;
    await this.getStateManager<number>().setState("crates", now);
    return now;
  }

  // The check and the write are in one turn, so no other call can take the crates between them:
  // the hold never goes below 0.
  async removeCrates(count: number): Promise<RemoveResult> {
    // The route validates the count, but the actor checks it too: anyone can call an actor
    // straight through the sidecar.
    requireValidCount(count);
    const crates = await this.crates();
    if (crates < count) {
      // Too few crates is a business answer, not a failure: return it and change nothing.
      return { ok: false, crates, reason: INSUFFICIENT_CRATES };
    }
    const left = crates - count;
    // Saved when the method returns.
    await this.getStateManager<number>().setState("crates", left);
    return { ok: true, crates: left, reason: null };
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

// The quartermaster moves crates between holds. It is an actor too, so it calls the holds the
// same way the routes do: through a proxy.
export class Quartermaster extends AbstractActor implements QuartermasterApi {
  async transfer(request: TransferRequest): Promise<TransferResult> {
    const quartermasterId = this.getActorId().getId();

    // Actor-to-actor calls: proxies to two other actors, built from this actor's own Dapr
    // client. Each call goes through the sidecar, which routes it to the hold's actor, and each
    // hold runs it as one of its own turns. This turn of the quartermaster waits meanwhile, so
    // concurrent transfers run one at a time.
    const holds = new ActorProxyBuilder<CargoHoldApi>(CargoHold, this.getDaprClient());
    const from = holds.build(new ActorId(request.from));
    const to = holds.build(new ActorId(request.to));

    // No calling back: the quartermaster calls the holds, and a hold never calls the
    // quartermaster. This turn is still running while the hold works, and without reentrancy
    // (which the JS SDK doesn't honour) a call back into the quartermaster would wait for this
    // turn to end, while this turn waits for the hold: a deadlock.
    const removed = await from.removeCrates(request.count);
    const transfers = await this.count();
    if (!removed.ok) {
      // The hold refused. Stop here: nothing was taken, so nothing is added and the transfer
      // isn't counted. The to hold wasn't called, so its count isn't known (0).
      console.log(
        `operations Quartermaster ${quartermasterId} refused ${request.count} crates from ${request.from}: ${removed.reason}`,
      );
      return { ok: false, reason: removed.reason, transfers, fromCrates: removed.crates, toCrates: 0 };
    }

    // No transactions across actors. Each hold is consistent with itself, not with the other
    // hold. If this addCrates failed after removeCrates succeeded, the crates would be gone:
    // nothing rolls back the remove. A process that needs to undo earlier steps (compensation)
    // belongs in Dapr Workflow, not in a chain of actor calls.
    const toCrates = await to.addCrates(request.count);

    // Counted in the quartermaster's own state, saved when this method returns.
    const total = transfers + 1;
    await this.getStateManager<number>().setState("transfers", total);

    console.log(
      `operations Quartermaster ${quartermasterId} moved ${request.count} crates from ${request.from} to ${request.to}`,
    );
    return { ok: true, reason: null, transfers: total, fromCrates: removed.crates, toCrates };
  }

  async getTransfers(): Promise<number> {
    return await this.count();
  }

  private async count(): Promise<number> {
    const [found, transfers] = await this.getStateManager<number>().tryGetState("transfers");
    return found && transfers !== null ? transfers : 0;
  }
}
