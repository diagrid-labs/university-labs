import type { RetryPolicy, WorkflowActivityContext, WorkflowContext } from "@dapr/dapr";
import { hullSensor } from "./sensorGrid.ts";

// The input of the workflow and of its first two activities.
export interface Repair {
  repairId: string;
  sensorId: string;
}

// The input of the restore activity.
interface Restore {
  repairId: string;
  sensorId: string;
  result: string;
}

// The workflow's output. The field order is the JSON key order.
interface RepairOutput {
  repairId: string;
  sensorId: string;
  result: string;
}

// How long the workflow waits for the inspection. Both apps read INSPECTION_TIMEOUT_SECONDS (the
// smoke test sets 5), and the default is 300 seconds. It is read once when the app starts, not in
// the workflow code: Dapr replays that code, and a value read there could change between a run and
// its replay.
const inspectionSeconds = (): number => {
  const value = process.env.INSPECTION_TIMEOUT_SECONDS ?? "";
  return /^[0-9]+$/.test(value) && Number(value) > 0 ? Number(value) : 300;
};
const INSPECTION_WAIT_SECONDS = inspectionSeconds();

// The restore activity calls an actor in another app. If sensor-grid is restarting, that call
// fails, and an activity that fails without a retry policy fails the whole workflow: the sensor
// would stay in maintenance forever. With a policy the workflow waits (a durable timer, which
// survives a restart) and calls the activity again. completeRepair sets the same values each
// time, so repeating it is safe. The intervals are in seconds.
const retryPolicy: RetryPolicy = { maxNumberOfAttempts: 5, firstRetryInterval: 1, backoffCoefficient: 2.0 };

// The same repair as the HullRepair actor in sensor-grid, as straight-line code: drone, patch,
// cure, wait for the inspection, restore. The actor needs a stage, two reminders and an
// unregister for this. Here Dapr keeps the position: every yield is a checkpoint, and after a
// restart the workflow carries on at the line it was waiting on, with the timer and the timeout
// still running. Because Dapr replays this generator from the top, it must be deterministic: no
// Date.now(), Math.random() or I/O here. Everything that touches the outside world is an
// activity. Activities are called by their registered name: passing the function would use its
// JS name.
export async function* hullRepairWorkflow(
  ctx: WorkflowContext,
  repair: Repair,
): AsyncGenerator<unknown, RepairOutput, any> {
  // The custom status is a value you choose. The GET endpoint shows it, so you can see what the
  // workflow is doing without reading its history.
  ctx.setCustomStatus("CURING");
  yield ctx.callActivity("DispatchDroneActivity", repair);
  yield ctx.callActivity("ApplyPatchActivity", repair);

  // A durable timer (in seconds): it lives in the Scheduler, so it survives a restart of the app.
  yield ctx.createTimer(10);
  // Dapr replays this generator after a restart, so log only when it is not replaying. Each line
  // then prints once.
  if (!ctx.isReplaying()) {
    console.log(`engineering ${repair.repairId} sealant cured`);
  }

  ctx.setCustomStatus("AWAITING_INSPECTION");
  // Waits for the external event InspectionPassed or for the timeout timer, whichever comes
  // first. An event that came in during the cure is kept by Dapr, and the yield below returns at
  // once. The one that loses is not cancelled: when the event wins, the timer stays pending, and
  // when it fires later nothing waits for it, so the workflow ignores it.
  const inspection = ctx.waitForExternalEvent("InspectionPassed");
  const timeout = ctx.createTimer(INSPECTION_WAIT_SECONDS);
  const winner = yield ctx.whenAny([inspection, timeout]);
  let result: string;
  if (winner === inspection) {
    if (!ctx.isReplaying()) {
      console.log(`engineering ${repair.repairId} inspection passed`);
    }
    result = "RESTORED";
  } else {
    // The timeout ran out first. The sensor is still handed back, with another result.
    result = "ESCALATED";
  }

  const restore: Restore = { repairId: repair.repairId, sensorId: repair.sensorId, result };
  yield ctx.callActivity("RestoreSensorActivity", restore, { retryPolicy });

  // The workflow's return value is its output.
  return { repairId: repair.repairId, sensorId: repair.sensorId, result };
}

const sleep = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));

// Activities are where a workflow touches the outside world. In this demo they only simulate the
// work: a drone flight and a patch take about a second each. Dapr runs an activity at least once.
export async function dispatchDroneActivity(_ctx: WorkflowActivityContext, repair: Repair): Promise<void> {
  await sleep(1000);
  console.log(`engineering ${repair.repairId} drone dispatched to ${repair.sensorId}`);
}

export async function applyPatchActivity(_ctx: WorkflowActivityContext, repair: Repair): Promise<void> {
  await sleep(1000);
  console.log(`engineering ${repair.repairId} patch applied`);
}

// Runs either way, with RESTORED after the inspection or ESCALATED after the timeout, and hands
// the sensor back: it calls the HullSensor actor in sensor-grid, which sets itself to active. The
// actor call is in an activity because workflow code is replayed, and an activity is not.
export async function restoreSensorActivity(_ctx: WorkflowActivityContext, restore: Restore): Promise<void> {
  await hullSensor(restore.sensorId).completeRepair(restore.result);
  console.log(`engineering ${restore.repairId} ${restore.sensorId} restored`);
}
