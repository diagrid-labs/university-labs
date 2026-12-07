import type { WorkflowActivityContext, WorkflowContext } from "@dapr/dapr";
import { setTimeout as sleep } from "node:timers/promises";

// The input of the workflow and of every activity.
export interface Diagnostics {
  runId: string;
  sensorId: string;
}

// The workflow's output. The field order is the JSON key order.
interface DiagnosticsResult {
  sensorId: string;
  power: string;
  signalDb: number;
  calibrationDrift: number;
  verdict: "PASS" | "FAIL";
}

// Task chaining: run the three checks one after the other. Every yield is a checkpoint, so after
// a crash the chain carries on with the first check that has not finished.
// Because Dapr replays this generator from the top, it must be deterministic: no Date.now(),
// Math.random(), I/O or timers here. Those belong in activities.
// Activities are called by their registered name: passing the function would use its JS name.
// The workflow doesn't touch the HullSensor actor: it only runs the checks. (Dapr itself runs
// the workflow as an actor, but that is the sidecar's business, not this code.)
export async function* diagnoseSensorWorkflow(
  ctx: WorkflowContext,
  diagnostics: Diagnostics,
): AsyncGenerator<unknown, DiagnosticsResult, any> {
  const power: string = yield ctx.callActivity("CheckPowerActivity", diagnostics);
  const signalDb: number = yield ctx.callActivity("CheckSignalActivity", diagnostics);
  const drift: number = yield ctx.callActivity("CheckCalibrationActivity", diagnostics);

  // The verdict is the workflow's own decision: the checks pass when power is OK and the drift
  // is small. With the fixed check values it is always PASS.
  const verdict = power === "OK" && drift < 1.0 ? "PASS" : "FAIL";
  // Dapr runs this generator again from the top after each yield, so the line is logged only
  // when the workflow is not replaying. That way it shows up once.
  if (!ctx.isReplaying()) {
    console.log(`engineering ${diagnostics.runId} verdict ${verdict}`);
  }
  // The workflow's return value is its output.
  return { sensorId: diagnostics.sensorId, power, signalDb, calibrationDrift: drift, verdict };
}

export async function checkPowerActivity(_ctx: WorkflowActivityContext, diagnostics: Diagnostics): Promise<string> {
  // A simulated check that takes a second. A fixed result keeps the demo predictable.
  await sleep(1000);
  console.log(`engineering ${diagnostics.runId} power OK`);
  return "OK";
}

export async function checkSignalActivity(_ctx: WorkflowActivityContext, diagnostics: Diagnostics): Promise<number> {
  await sleep(1000);
  console.log(`engineering ${diagnostics.runId} signal -42 dB`);
  return -42;
}

export async function checkCalibrationActivity(
  _ctx: WorkflowActivityContext,
  diagnostics: Diagnostics,
): Promise<number> {
  await sleep(1000);
  console.log(`engineering ${diagnostics.runId} calibration drift 0.4`);
  return 0.4;
}
