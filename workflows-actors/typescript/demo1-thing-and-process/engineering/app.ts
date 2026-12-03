import { DaprWorkflowClient, WorkflowRuntime, WorkflowRuntimeStatus } from "@dapr/dapr";
import express, { type NextFunction, type Request, type Response } from "express";
import { randomUUID } from "node:crypto";
import {
  checkCalibrationActivity,
  checkPowerActivity,
  checkSignalActivity,
  diagnoseSensorWorkflow,
  type Diagnostics,
} from "./workflow.ts";

// Both fields are optional. A missing, null or empty runId becomes diag- plus 8 hex characters,
// and a missing sensorId becomes node-a1.
interface DiagnosticsRequest {
  runId?: string | null;
  sensorId?: string | null;
}

// The runtime connects to the sidecar and runs the workflow and activity code it is sent. Each
// one is registered under an explicit name, the same in every language of this track.
const workflowRuntime = new WorkflowRuntime()
  .registerWorkflowByName("DiagnoseSensorWorkflow", diagnoseSensorWorkflow)
  .registerActivityWithName("CheckPowerActivity", checkPowerActivity)
  .registerActivityWithName("CheckSignalActivity", checkSignalActivity)
  .registerActivityWithName("CheckCalibrationActivity", checkCalibrationActivity);
// The client starts and inspects workflows.
const workflowClient = new DaprWorkflowClient();

const app = express();
app.use(express.json());

app.post("/diagnostics", async (req: Request, res: Response) => {
  const body: DiagnosticsRequest = req.body ?? {};
  const runId = body.runId || `diag-${randomUUID().slice(0, 8)}`;
  const sensorId = body.sensorId || "node-a1";
  const diagnostics: Diagnostics = { runId, sensorId };
  // The run ID becomes the workflow instance ID. The call returns as soon as the sidecar has
  // scheduled the workflow; the workflow itself runs in the background.
  await workflowClient.scheduleNewWorkflow("DiagnoseSensorWorkflow", diagnostics, runId);
  res.status(202).json({ runId });
});

app.get("/diagnostics/:runId", async (req: Request<{ runId: string }>, res: Response) => {
  const { runId } = req.params;
  // The sidecar reads the workflow's state from the state store.
  const state = await workflowClient.getWorkflowState(runId, true);
  if (!state) {
    res.status(404).json({ error: "DIAGNOSTICS_NOT_FOUND" });
    return;
  }
  // WorkflowRuntimeStatus is a numeric enum; look up its name. In-between statuses show as
  // RUNNING, so the learner only sees five statuses.
  const name = WorkflowRuntimeStatus[state.runtimeStatus];
  const status = ["PENDING", "CONTINUED_AS_NEW", "STALLED"].includes(name) ? "RUNNING" : name;
  res.json({ runId, status, output: state.getOutput() ?? null });
});

// One error handler for every route: Express 5 passes errors thrown in async handlers here.
// Errors Express raises itself, such as a malformed JSON body, carry their own status and go to
// Express's default handler. Anything else is a failed workflow call and becomes the agreed 500.
app.use((err: Error & { status?: number }, _req: Request, res: Response, next: NextFunction) => {
  if (err.status) {
    next(err);
    return;
  }
  console.warn(`engineering workflow call failed: ${err.message}`);
  res.status(500).json({ error: "WORKFLOW_ERROR" });
});

// Start the runtime before taking requests, so a run can start as soon as it is scheduled.
await workflowRuntime.start();
app.listen(5301, "127.0.0.1");
