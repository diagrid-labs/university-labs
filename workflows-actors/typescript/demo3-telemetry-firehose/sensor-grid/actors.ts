import { AbstractActor } from "@dapr/dapr";

// The view both methods return. `lastReading` is null for a sensor that never reported.
export interface SensorView {
  sensorId: string;
  lastReading: number | null;
  readings: number;
}

// The contract callers program against. The route calls it through a proxy, and the actor
// implements it.
export interface HullSensorApi {
  recordReading(hullTempC: number): Promise<SensorView>;
  getStatus(): Promise<SensorView>;
}

// The input rules, the same in every language of the track. app.ts imports them for its own
// check, and the actor checks the reading too.
export const MIN_HULL_TEMP_C = -273;
export const MAX_HULL_TEMP_C = 2000;

// A hull temperature is a number from -273 to 2000. Strings, null and NaN are not.
export const validReading = (hullTempC: unknown): hullTempC is number =>
  typeof hullTempC === "number" &&
  Number.isFinite(hullTempC) &&
  hullTempC >= MIN_HULL_TEMP_C &&
  hullTempC <= MAX_HULL_TEMP_C;

// One HullSensor actor exists per sensor ID: node-a1 and node-a2 are two actors, each with its
// own state. Nothing in the app creates them. Dapr activates an actor the first time it is
// called, and runs at most one call per actor at a time (a "turn"). The class name is the actor
// type.
export class HullSensor extends AbstractActor implements HullSensorApi {
  // Runs when Dapr activates this sensor: on its first call, or on the first call after it was
  // deactivated.
  async onActivate(): Promise<void> {
    console.log(`sensor-grid HullSensor ${this.sensorId()} activated`);
  }

  // Runs when Dapr deactivates this sensor after it has been idle for the idle timeout (15s, set
  // in app.ts). The state stays in the actor state store, so nothing is lost.
  async onDeactivate(): Promise<void> {
    console.log(`sensor-grid HullSensor ${this.sensorId()} deactivated`);
  }

  async recordReading(hullTempC: number): Promise<SensorView> {
    // The route validates the reading, but the actor checks it too: anyone can call an actor
    // straight through the sidecar. It uses the same rule as the route.
    if (!validReading(hullTempC)) {
      throw new Error(`hullTempC must be from ${MIN_HULL_TEMP_C} to ${MAX_HULL_TEMP_C}, got ${hullTempC}`);
    }

    // No other call to this sensor can run between this read and the write: that is the turn.
    const readings = (await this.readCount()) + 1;
    // The SDK saves the state when the method returns, so there is no save call here.
    await this.getStateManager<number>().setState("lastReading", hullTempC);
    await this.getStateManager<number>().setState("readings", readings);

    // One decimal, in every language: 42.0, not 42.
    console.log(`sensor-grid HullSensor ${this.sensorId()} reading ${hullTempC.toFixed(1)}, readings ${readings}`);
    return { sensorId: this.sensorId(), lastReading: hullTempC, readings };
  }

  async getStatus(): Promise<SensorView> {
    // A sensor that never reported has no state yet. tryGetState reports a missing key, and
    // reading it doesn't create any state.
    const [found, lastReading] = await this.getStateManager<number>().tryGetState("lastReading");
    return {
      sensorId: this.sensorId(),
      lastReading: found ? lastReading : null,
      readings: await this.readCount(),
    };
  }

  private sensorId(): string {
    return this.getActorId().getId();
  }

  private async readCount(): Promise<number> {
    const [found, readings] = await this.getStateManager<number>().tryGetState("readings");
    return found && readings !== null ? readings : 0;
  }
}
