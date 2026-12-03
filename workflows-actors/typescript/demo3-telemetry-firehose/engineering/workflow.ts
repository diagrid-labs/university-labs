import { DaprClient, type WorkflowActivityContext, type WorkflowContext } from "@dapr/dapr";

// The input of the workflow and of its one activity.
export interface Reading {
  sensorId: string;
  hullTempC: number;
}

// One DaprClient for the app's lifetime: it holds the connection to the sidecar. The activity
// uses it to save the reading with the State API.
const daprClient = new DaprClient({ daprHost: "127.0.0.1", daprPort: "3530" });

// One workflow per reading, with one activity. Even this small, a workflow keeps a history in
// the state store: metadata, its custom status and six history events, 8 keys that stay until
// the workflow is purged. Because Dapr replays this generator from the top, it must be
// deterministic: no Date.now(), Math.random(), I/O or timers here. The state is saved in the
// activity. Activities are called by their registered name: passing the function would use its
// JS name.
export async function* recordReadingWorkflow(
  ctx: WorkflowContext,
  reading: Reading,
): AsyncGenerator<unknown, undefined, any> {
  yield ctx.callActivity("StoreReadingActivity", reading);
  // No output: the reading is in the state store.
}

// The activity writes the reading under one key per sensor, with the State API of the sidecar
// (store "statestore"). It only writes: there is no read first. Saving the same key with the
// same value twice changes nothing, so running again after a crash is safe.
export async function storeReadingActivity(_ctx: WorkflowActivityContext, reading: Reading): Promise<void> {
  await daprClient.state.save("statestore", [
    { key: `last-reading-${reading.sensorId}`, value: reading.hullTempC },
  ]);
}
