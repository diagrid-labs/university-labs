import type { RetryPolicy, WorkflowActivityContext, WorkflowContext } from "@dapr/dapr";
import { hullSensor } from "./sensorGrid.ts";

// The input of the workflow.
export interface Rollout {
  rolloutId: string;
  version: string;
  sensors: string[];
}

// The input of the activity.
interface Install {
  sensorId: string;
  version: string;
}

// The workflow's output. The field order is the JSON key order.
interface RolloutResult {
  version: string;
  sensors: string[];
}

// An actor call that fails while the apps are going down ("context canceled") is a failed
// activity, and an activity that fails without a retry policy fails the whole workflow. With a
// policy the workflow waits (a durable timer, which survives the restart) and calls the activity
// again. The intervals are in seconds.
const retryPolicy: RetryPolicy = { maxNumberOfAttempts: 5, firstRetryInterval: 1, backoffCoefficient: 2.0 };

// Task chaining over a list: one activity per sensor, one after the other. Every yield is a
// checkpoint: Dapr saves the workflow's progress after each finished activity. After a crash the
// workflow restarts, skips the nodes that are done and carries on with the first one that isn't.
// Because Dapr replays this generator from the top, it must be deterministic: no Date.now(),
// Math.random(), I/O or timers here. The actor calls happen in the activity.
// Activities are called by their registered name: passing the function would use its JS name.
export async function* firmwareRolloutWorkflow(
  ctx: WorkflowContext,
  rollout: Rollout,
): AsyncGenerator<unknown, RolloutResult, any> {
  for (const sensorId of rollout.sensors) {
    const install: Install = { sensorId, version: rollout.version };
    yield ctx.callActivity("InstallFirmwareActivity", install, { retryPolicy });
  }

  // The workflow's return value is its output.
  return { version: rollout.version, sensors: rollout.sensors };
}

// The activity calls the HullSensor actor in sensor-grid. Dapr runs an activity at least once:
// when the app crashes while it is running (here: during the 3 second install), the activity runs
// again after the restart. That is why installFirmware has to be idempotent: installing a version
// a sensor already has changes nothing.
export async function installFirmwareActivity(_ctx: WorkflowActivityContext, install: Install): Promise<string> {
  return await hullSensor(install.sensorId).installFirmware(install.version);
}
