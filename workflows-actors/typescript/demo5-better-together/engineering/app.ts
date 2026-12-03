import { DaprWorkflowClient, WorkflowRuntime, WorkflowRuntimeStatus } from "@dapr/dapr";
import express, { type NextFunction, type Request, type Response } from "express";
import {
  applyPatchActivity,
  dispatchDroneActivity,
  hullRepairWorkflow,
  restoreSensorActivity,
  type Repair,
} from "./workflow.ts";

// IDs are lowercase letters, digits and dashes, at most 40 characters. JavaScript's "$" also
// matches before a trailing newline, so that is ruled out separately.
const validId = (id: unknown): id is string =>
  typeof id === "string" && /^[a-z0-9-]{1,40}$/.test(id) && !id.includes("\n");

// The runtime connects to the sidecar and runs the workflow and activity code it is sent. Each
// one is registered under an explicit name, the same in every language of this track.
const workflowRuntime = new WorkflowRuntime()
  .registerWorkflowByName("HullRepairWorkflow", hullRepairWorkflow)
  .registerActivityWithName("DispatchDroneActivity", dispatchDroneActivity)
  .registerActivityWithName("ApplyPatchActivity", applyPatchActivity)
  .registerActivityWithName("RestoreSensorActivity", restoreSensorActivity);
// The client starts and inspects workflows.
const workflowClient = new DaprWorkflowClient();

const app = express();
app.use(express.json());

// A repair that doesn't exist (404), an ID that is refused (400) or an inspection that is not
// wanted or already running (409). Routes throw it, and the error handler at the bottom turns it into the error body.
class RepairError extends Error {
  constructor(
    readonly code: string,
    readonly statusCode: number,
  ) {
    super(code);
  }
}

// The gRPC status code AlreadyExists.
const ALREADY_EXISTS = 6;

app.post("/repairs", async (req: Request, res: Response) => {
  // A body that is not a JSON object with two string IDs has no valid IDs.
  const { repairId, sensorId }: { repairId?: unknown; sensorId?: unknown } = req.body ?? {};
  if (!validId(repairId) || !validId(sensorId)) {
    throw new RepairError("INVALID_ID", 400);
  }
  const repair: Repair = { repairId, sensorId };
  // The repair ID becomes the workflow instance ID. The call returns as soon as the sidecar has
  // scheduled the workflow; the workflow itself runs in the background.
  try {
    await workflowClient.scheduleNewWorkflow("HullRepairWorkflow", repair, repairId);
  } catch (err) {
    // Dapr answers gRPC AlreadyExists (code 6) when a workflow with this ID is still running.
    // The sensor-grid actor needs to tell that apart from a real failure: it counts a repair that
    // already runs as started. Every other error stays an error.
    if ((err as { code?: number }).code === ALREADY_EXISTS) {
      throw new RepairError("REPAIR_ALREADY_EXISTS", 409);
    }
    throw err;
  }
  res.status(202).json({ repairId });
});

// WorkflowRuntimeStatus is a numeric enum; look up its name. In-between statuses show as
// RUNNING, so the learner only sees five statuses.
function statusOf(runtimeStatus: WorkflowRuntimeStatus): string {
  const name = WorkflowRuntimeStatus[runtimeStatus];
  return ["PENDING", "CONTINUED_AS_NEW", "STALLED"].includes(name) ? "RUNNING" : name;
}

app.get("/repairs/:repairId", async (req: Request<{ repairId: string }>, res: Response) => {
  const { repairId } = req.params;
  if (!validId(repairId)) {
    throw new RepairError("INVALID_ID", 400);
  }
  // The sidecar reads the workflow's state from the state store.
  const state = await workflowClient.getWorkflowState(repairId, true);
  if (!state) {
    throw new RepairError("REPAIR_NOT_FOUND", 404);
  }
  const status = statusOf(state.runtimeStatus);
  // getCustomStatus reads the stored JSON back into the string the workflow set. It is undefined
  // until the workflow's first line has run.
  const customStatus = state.getCustomStatus<string>() ?? null;
  res.json({ repairId, status, customStatus, output: state.getOutput() ?? null });
});

app.post("/repairs/:repairId/inspection", async (req: Request<{ repairId: string }>, res: Response) => {
  const { repairId } = req.params;
  if (!validId(repairId)) {
    throw new RepairError("INVALID_ID", 400);
  }
  const state = await workflowClient.getWorkflowState(repairId, false);
  if (!state) {
    throw new RepairError("REPAIR_NOT_FOUND", 404);
  }
  // An inspection only means something to a repair that is still running.
  if (statusOf(state.runtimeStatus) !== "RUNNING") {
    throw new RepairError("NOT_AWAITING_INSPECTION", 409);
  }
  // Raising an event sends it to the workflow instance. If the workflow isn't waiting for it yet
  // (it is still curing), Dapr keeps the event until the workflow asks for it.
  await workflowClient.raiseEvent(repairId, "InspectionPassed");
  res.status(202).json({ repairId });
});

// One error handler for every route: Express 5 passes errors thrown in async handlers here.
// A RepairError is a refusal with its own body. A body that cannot be parsed (malformed JSON, too
// large) on the start route has no valid IDs. Anything else is a failed workflow call and becomes
// the agreed 500.
app.use((err: Error & { status?: number }, req: Request, res: Response, next: NextFunction) => {
  if (err instanceof RepairError) {
    res.status(err.statusCode).json({ error: err.code });
    return;
  }
  if (err.status && req.method === "POST" && req.path.replace(/\/$/, "") === "/repairs") {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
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
