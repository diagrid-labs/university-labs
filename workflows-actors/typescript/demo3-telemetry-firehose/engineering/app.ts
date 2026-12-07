import { DaprWorkflowClient, WorkflowRuntime, WorkflowRuntimeStatus } from "@dapr/dapr";
import express, { type NextFunction, type Request, type Response } from "express";
import { randomUUID } from "node:crypto";
import { hullSensor } from "./sensorGrid.ts";
import { recordReadingWorkflow, storeReadingActivity, type Reading } from "./workflow.ts";

// How many readings a burst sends.
const BURST_READINGS = 100;

// Sensor IDs are lowercase letters, digits and dashes, at most 40 characters. JavaScript's "$"
// also matches before a trailing newline, so that is ruled out separately.
const validId = (id: string): boolean => /^[a-z0-9-]{1,40}$/.test(id) && !id.includes("\n");

// The runtime connects to the sidecar and runs the workflow and activity code it is sent. Each
// one is registered under an explicit name, the same in every language of this track.
const workflowRuntime = new WorkflowRuntime()
  .registerWorkflowByName("RecordReadingWorkflow", recordReadingWorkflow)
  .registerActivityWithName("StoreReadingActivity", storeReadingActivity);
// The client starts and inspects workflows.
const workflowClient = new DaprWorkflowClient();

const app = express();

app.post("/sensors/:sensorId/burst", async (req: Request<{ sensorId: string }>, res: Response) => {
  const { sensorId } = req.params;
  if (!validId(sensorId)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  // A missing mode, or one given twice, is not "actor" or "workflow" either.
  const mode = req.query.mode;
  if (mode !== "actor" && mode !== "workflow") {
    res.status(400).json({ error: "INVALID_MODE" });
    return;
  }

  // One ID per burst, so every workflow of a burst is new and a second burst doesn't collide
  // with the first (finished workflows stay in the state store until they are purged).
  const burstId = randomUUID().replaceAll("-", "").slice(0, 8);

  // The readings go one after the other, each one finished before the next starts. That
  // measures the cost of one update, not concurrency: sending them at the same time is a
  // different question (see the dapr-actors track).
  const started = performance.now();
  for (let i = 1; i <= BURST_READINGS; i++) {
    // Reading i counts from 1: 40.5, 41.0, 41.5, 42.0, 40.0, ... The 100th reading is 40.0.
    const hullTempC = 40 + (i % 5) * 0.5;

    if (mode === "actor") {
      // One actor call. The actor saves its state and answers.
      await hullSensor(sensorId).recordReading(hullTempC);
    } else {
      // One workflow per reading. Scheduling returns at once, so the endpoint waits for the
      // workflow to complete before it sends the next reading. Each workflow keeps its own
      // history in the state store until it is purged.
      const instanceId = `reading-${burstId}-${i}`;
      const reading: Reading = { sensorId, hullTempC };
      await workflowClient.scheduleNewWorkflow("RecordReadingWorkflow", reading, instanceId);
      const state = await workflowClient.waitForWorkflowCompletion(instanceId);
      if (state?.runtimeStatus !== WorkflowRuntimeStatus.COMPLETED) {
        const status = state ? WorkflowRuntimeStatus[state.runtimeStatus] : "unknown";
        throw new Error(`workflow ${instanceId} ended as ${status}`);
      }
    }
  }
  const durationMs = Math.round(performance.now() - started);

  // The duration is shown, not compared: the demo is about what each way writes and keeps.
  console.log(`engineering burst ${sensorId} mode=${mode} readings=${BURST_READINGS} durationMs=${durationMs}`);
  res.json({ mode, readings: BURST_READINGS, durationMs });
});

// One error handler for every route: Express 5 passes errors thrown in async handlers here.
// A failed actor call, workflow call or workflow becomes the agreed 500.
app.use((err: Error, _req: Request, res: Response, _next: NextFunction) => {
  console.warn(`engineering workflow call failed: ${err.message}`);
  res.status(500).json({ error: "WORKFLOW_ERROR" });
});

// Start the runtime before taking requests, so a run can start as soon as it is scheduled.
await workflowRuntime.start();
app.listen(5301, "127.0.0.1");
