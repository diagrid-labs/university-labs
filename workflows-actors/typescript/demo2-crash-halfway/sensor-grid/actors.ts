import { AbstractActor, ActorId, ActorProxyBuilder } from "@dapr/dapr";
import { setTimeout as sleep } from "node:timers/promises";

// The view the sensor methods return. `lastReading` is null for a sensor that never reported,
// and `firmware` is "2.3" until a rollout installs another version.
export interface SensorView {
  sensorId: string;
  lastReading: number | null;
  readings: number;
  firmware: string;
}

// One node of a hub and the firmware it runs.
export interface SensorFirmware {
  sensorId: string;
  firmware: string;
}

// What a hub reports: the firmware of each of its nodes.
export interface HubView {
  hubId: string;
  sensors: SensorFirmware[];
}

// What a finished rollout answers: the version and what each node runs.
export interface RolloutResult extends HubView {
  version: string;
}

// The contract callers program against. The route calls it through a proxy, and the actor
// implements it.
export interface HullSensorApi {
  recordReading(hullTempC: number): Promise<SensorView>;
  getStatus(): Promise<SensorView>;
  installFirmware(version: string): Promise<string>;
}

// The contract of the SensorHub actor. A hub owns three sensor nodes.
export interface SensorHubApi {
  // Installs a firmware version on the hub's nodes, one after the other (about 9 seconds).
  rolloutFirmware(version: string): Promise<RolloutResult>;
  // Reads the firmware of the hub's nodes.
  getFirmware(): Promise<HubView>;
}

// The firmware of a sensor that never had one installed.
const DEFAULT_FIRMWARE = "2.3";

// The nodes of every hub are fixed in code.
const NODES = ["node-a1", "node-a2", "node-a3"];

// A firmware version is two numbers with a dot, such as 2.4. [0-9], because \d would also match
// digits of other scripts, and the trailing newline JavaScript's "$" allows is ruled out.
export const validVersion = (version: unknown): version is string =>
  typeof version === "string" && /^[0-9]+\.[0-9]+$/.test(version) && !version.includes("\n");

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
    return { sensorId: this.sensorId(), lastReading: hullTempC, readings, firmware: await this.firmware() };
  }

  async getStatus(): Promise<SensorView> {
    // A sensor that never reported has no state yet. tryGetState reports a missing key, and
    // reading it doesn't create any state.
    const [found, lastReading] = await this.getStateManager<number>().tryGetState("lastReading");
    return {
      sensorId: this.sensorId(),
      lastReading: found ? lastReading : null,
      readings: await this.readCount(),
      firmware: await this.firmware(),
    };
  }

  async installFirmware(version: string): Promise<string> {
    if (!validVersion(version)) {
      throw new Error("version must look like 2.4");
    }

    // A simulated install. It runs inside this sensor's turn, so no other call to this sensor
    // runs until it is done. If the app stops during these 3 seconds, the version is not saved
    // and the sensor still runs the old firmware.
    await sleep(3000);

    // Saving the version it already has changes nothing, so a repeated install is harmless.
    // setState only caches the value; the SDK would save it when the method returns. Save it
    // now, so the log line below is only written once the version is stored.
    await this.getStateManager<string>().setState("firmware", version);
    await this.getStateManager<string>().saveState();

    console.log(`sensor-grid HullSensor ${this.sensorId()} firmware ${version} installed`);
    return version;
  }

  private sensorId(): string {
    return this.getActorId().getId();
  }

  private async firmware(): Promise<string> {
    const [found, firmware] = await this.getStateManager<string>().tryGetState("firmware");
    return found && firmware ? firmware : DEFAULT_FIRMWARE;
  }

  private async readCount(): Promise<number> {
    const [found, readings] = await this.getStateManager<number>().tryGetState("readings");
    return found && readings !== null ? readings : 0;
  }
}

// A hub actor orchestrates a firmware rollout over its three nodes.
//
// This is a hand-made orchestrator, and it has no checkpoint: the position in the loop lives only
// in memory. If the app crashes after the first node, nothing remembers that the rollout was
// running, and nothing finishes it. The workflow in the engineering app does the same rollout
// with a checkpoint after every step.
export class SensorHub extends AbstractActor implements SensorHubApi {
  async rolloutFirmware(version: string): Promise<RolloutResult> {
    // One call after the other. Each call is a turn of another actor and takes 3 seconds.
    for (const node of NODES) {
      await this.sensor(node).installFirmware(version);
    }

    // The hub counts its finished rollouts in its own state. A crash before this line leaves no
    // trace of the rollout at all.
    const [, rollouts] = await this.getStateManager<number>().tryGetState("rollouts");
    await this.getStateManager<number>().setState("rollouts", (rollouts ?? 0) + 1);

    return { hubId: this.hubId(), version, sensors: await this.readFirmware() };
  }

  async getFirmware(): Promise<HubView> {
    return { hubId: this.hubId(), sensors: await this.readFirmware() };
  }

  private async readFirmware(): Promise<SensorFirmware[]> {
    const sensors: SensorFirmware[] = [];
    for (const node of NODES) {
      const status = await this.sensor(node).getStatus();
      sensors.push({ sensorId: node, firmware: status.firmware });
    }
    return sensors;
  }

  // An actor calls another actor through a proxy, the same way the routes do.
  private sensor(nodeId: string): HullSensorApi {
    return new ActorProxyBuilder<HullSensorApi>(HullSensor, this.getDaprClient()).build(new ActorId(nodeId));
  }

  private hubId(): string {
    return this.getActorId().getId();
  }
}
