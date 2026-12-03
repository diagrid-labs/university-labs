import { AbstractActor } from "@dapr/dapr";

// The view both methods return. `lastReading` is null for a sensor that never reported. The field
// order is the JSON key order. `repairId` is only there when this reading started a repair:
// undefined is left out of the JSON, so a reading that started nothing has no "repairId" key.
export interface SensorView {
  sensorId: string;
  lastReading: number | null;
  readings: number;
  mode: string;
  repairs: number;
  repairId?: string;
}

// The contract callers program against. The route calls it through a proxy, and the actor
// implements it.
export interface HullSensorApi {
  recordReading(hullTempC: number): Promise<SensorView>;
  getStatus(): Promise<SensorView>;
  completeRepair(result: string): Promise<void>;
}

// A reading over this temperature (in degrees C) needs a repair.
const HULL_TEMP_LIMIT_C = 80.0;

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

    // No other call to this sensor can run between these reads and the writes: that is the turn.
    const readings = (await this.readState<number>("readings", 0)) + 1;
    let mode = await this.readState<string>("mode", "active");
    let repairs = await this.readState<number>("repairs", 0);
    const hot = hullTempC > HULL_TEMP_LIMIT_C;
    const reading = hullTempC.toFixed(1);
    let repairId: string | undefined;

    if (hot && mode === "active") {
      // The ID is made from the sensor and its repair count, not from a random value. If this turn
      // fails after engineering has started the repair, nothing below is saved, so the next hot
      // reading asks for the same ID again. engineering refuses an ID that is already running
      // (409), and startRepair treats that as "already started".
      repairId = `repair-${this.sensorId()}-${repairs + 1}`;

      // The call to engineering comes BEFORE the state change. If it fails, it throws: the turn
      // fails and nothing is saved, so the sensor stays active and the next hot reading tries
      // again. The other way round could leave a sensor in maintenance with no repair behind it,
      // and nothing would ever set it back.
      await this.startRepair(repairId);

      // Same turn: no other call can reach this sensor between the start and the change, so a
      // second hot reading finds the sensor in maintenance and starts no second repair.
      mode = "maintenance";
      repairs++;
      await this.getStateManager<string>().setState("mode", mode);
      await this.getStateManager<number>().setState("repairs", repairs);
      console.log(`sensor-grid HullSensor ${this.sensorId()} reading ${reading} over limit, repair ${repairId} started`);
    } else if (hot) {
      console.log(`sensor-grid HullSensor ${this.sensorId()} reading ${reading} over limit, repair already under way`);
    } else {
      // One decimal, in every language: 42.0, not 42.
      console.log(`sensor-grid HullSensor ${this.sensorId()} reading ${reading}, readings ${readings}`);
    }

    // The SDK saves the state when the method returns, so there is no save call here.
    await this.getStateManager<number>().setState("lastReading", hullTempC);
    await this.getStateManager<number>().setState("readings", readings);
    return { sensorId: this.sensorId(), lastReading: hullTempC, readings, mode, repairs, repairId };
  }

  // Starts the repair workflow in engineering with service invocation: the request goes to this
  // app's own sidecar, and the dapr-app-id header tells it to forward the call to the app with ID
  // "engineering". There is no URL or port of engineering in this app.
  private async startRepair(repairId: string): Promise<void> {
    const sidecar = `http://localhost:${process.env.DAPR_HTTP_PORT ?? "3560"}`;
    const response = await fetch(`${sidecar}/repairs`, {
      method: "POST",
      headers: { "dapr-app-id": "engineering", "content-type": "application/json" },
      body: JSON.stringify({ repairId, sensorId: this.sensorId() }),
      // A hung call must not hold this sensor's turn forever.
      signal: AbortSignal.timeout(10_000),
    });
    // 202: started. 409: this repair ID is already running, which counts as started.
    if (response.status !== 409 && !response.ok) {
      throw new Error(`engineering answered ${response.status} to the repair start`);
    }
  }

  // Called by the workflow's last activity. Setting the same values again changes nothing, so the
  // workflow may retry this call.
  async completeRepair(result: string): Promise<void> {
    await this.getStateManager<string>().setState("mode", "active");
    await this.getStateManager<string>().setState("lastRepairResult", result);
    console.log(`sensor-grid HullSensor ${this.sensorId()} repair finished with ${result}, mode active`);
  }

  async getStatus(): Promise<SensorView> {
    // A sensor that never reported has no state yet. tryGetState reports a missing key, and
    // reading it doesn't create any state.
    const [found, lastReading] = await this.getStateManager<number>().tryGetState("lastReading");
    return {
      sensorId: this.sensorId(),
      lastReading: found ? lastReading : null,
      readings: await this.readState<number>("readings", 0),
      mode: await this.readState<string>("mode", "active"),
      repairs: await this.readState<number>("repairs", 0),
    };
  }

  private sensorId(): string {
    return this.getActorId().getId();
  }

  // tryGetState reports a missing key, so a sensor without that state gets the fallback.
  private async readState<T>(key: string, fallback: T): Promise<T> {
    const [found, value] = await this.getStateManager<T>().tryGetState(key);
    return found && value !== null ? value : fallback;
  }
}
