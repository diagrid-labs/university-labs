import { DaprWorkflowClient, WorkflowRuntime, WorkflowRuntimeStatus } from "@dapr/dapr";
import express, { type NextFunction, type Request, type Response } from "express";
import { randomUUID } from "node:crypto";
import { firmwareRolloutWorkflow, installFirmwareActivity, type Rollout } from "./workflow.ts";

// Both fields are optional. A missing, null or empty rolloutId becomes rollout- plus 8 hex
// characters, and a missing or null version becomes 2.4, in the route.
interface RolloutRequest {
  rolloutId?: unknown;
  version?: unknown;
}

// The three nodes of the hub, fixed like in sensor-grid.
const SENSORS = ["node-a1", "node-a2", "node-a3"];

// A rollout without a version installs 2.4.
const DEFAULT_VERSION = "2.4";

// Rollout IDs are lowercase letters, digits and dashes, at most 40 characters. JavaScript's "$"
// also matches before a trailing newline, so that is ruled out separately.
const validId = (id: string): boolean => /^[a-z0-9-]{1,40}$/.test(id) && !id.includes("\n");

// A firmware version is two numbers with a dot, such as 2.4. [0-9], because \d would also match
// digits of other scripts.
const validVersion = (version: unknown): version is string =>
  typeof version === "string" && /^[0-9]+\.[0-9]+$/.test(version) && !version.includes("\n");

// The runtime connects to the sidecar and runs the workflow and activity code it is sent. Each
// one is registered under an explicit name, the same in every language of this track.
const workflowRuntime = new WorkflowRuntime()
  .registerWorkflowByName("FirmwareRolloutWorkflow", firmwareRolloutWorkflow)
  .registerActivityWithName("InstallFirmwareActivity", installFirmwareActivity);
// The client starts and inspects workflows.
const workflowClient = new DaprWorkflowClient();

const app = express();
app.use(express.json());

app.post("/rollouts", async (req: Request, res: Response) => {
  const body: RolloutRequest = req.body ?? {};
  const rolloutId = body.rolloutId || `rollout-${randomUUID().slice(0, 8)}`;
  if (typeof rolloutId !== "string" || !validId(rolloutId)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  // A missing or null version is the default. Anything else must be a string that looks like
  // 2.4, so a number or an empty string is INVALID_VERSION.
  const version = body.version ?? DEFAULT_VERSION;
  if (!validVersion(version)) {
    res.status(400).json({ error: "INVALID_VERSION" });
    return;
  }
  const rollout: Rollout = { rolloutId, version, sensors: SENSORS };
  // The rollout ID becomes the workflow instance ID. The call returns as soon as the sidecar has
  // scheduled the workflow; the workflow itself runs in the background.
  await workflowClient.scheduleNewWorkflow("FirmwareRolloutWorkflow", rollout, rolloutId);
  res.status(202).json({ rolloutId });
});

app.get("/rollouts/:rolloutId", async (req: Request<{ rolloutId: string }>, res: Response) => {
  const { rolloutId } = req.params;
  if (!validId(rolloutId)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  // The sidecar reads the workflow's state from the state store.
  const state = await workflowClient.getWorkflowState(rolloutId, true);
  if (!state) {
    res.status(404).json({ error: "ROLLOUT_NOT_FOUND" });
    return;
  }
  // WorkflowRuntimeStatus is a numeric enum; look up its name. In-between statuses show as
  // RUNNING, so the learner only sees five statuses.
  const name = WorkflowRuntimeStatus[state.runtimeStatus];
  const status = ["PENDING", "CONTINUED_AS_NEW", "STALLED"].includes(name) ? "RUNNING" : name;
  res.json({ rolloutId, status, output: state.getOutput() ?? null });
});

// One error handler for every route: Express 5 passes errors thrown in async handlers here.
// A body that cannot be parsed (malformed JSON, too large) is an invalid version. Other errors
// Express raises itself carry their own status and go to Express's default handler. Anything else
// is a failed workflow call and becomes the agreed 500.
app.use((err: Error & { status?: number }, req: Request, res: Response, next: NextFunction) => {
  if (err.status && req.method === "POST" && req.path.replace(/\/$/, "") === "/rollouts") {
    res.status(400).json({ error: "INVALID_VERSION" });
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
