import { ActorId, ActorProxyBuilder, DaprServer } from "@dapr/dapr";
import express, { type NextFunction, type Request, type Response } from "express";
import { HullRepair, type HullRepairApi } from "./actors.ts";

const app = express();

// The server hosts the actors: it adds the routes the sidecar calls to this Express app. The
// client options say where the sidecar is, and the actor options tell Dapr how to run the repairs.
const server = new DaprServer({
  serverHost: "127.0.0.1",
  serverPort: "5601",
  serverHttp: app,
  clientOptions: {
    daprHost: "127.0.0.1",
    daprPort: "3560",
    actor: {
      // These are Go durations such as "15s", not ISO 8601 ones.
      // Dapr deactivates a repair that has had no calls for 15 seconds. Its state and its
      // reminders stay in the store and the Scheduler, and a firing reminder activates it again.
      actorIdleTimeout: "15s",
      // When an actor moves to another app instance, Dapr waits up to 10 seconds for its
      // running call to finish before it moves it.
      drainOngoingCallTimeout: "10s",
      drainRebalancedActors: true,
    },
  },
});

// The DaprServer constructor already added its own JSON body parser to `app`. express.json() must
// come after it: it skips a body that is already read, whereas placed first it makes the actor
// calls fail with "stream is not readable".
app.use(express.json());

// IDs are lowercase letters, digits and dashes, at most 40 characters. JavaScript's "$" also
// matches before a trailing newline, so that is ruled out separately to make the match cover the
// whole ID.
const validId = (id: unknown): id is string =>
  typeof id === "string" && /^[a-z0-9-]{1,40}$/.test(id) && !id.includes("\n");

// There is no new HullRepair() here. The proxy only names the actor type and the ID, and Dapr
// finds (or activates) that actor and sends it the call.
const repairs = new ActorProxyBuilder<HullRepairApi>(HullRepair, server.client);
const repair = (id: string): HullRepairApi => repairs.build(new ActorId(id));

// The call answers after about 2 seconds: the drone and the patch run inside the actor's start.
// The cure and the wait for the inspection then run on reminders, in the background.
app.post("/actor-repairs", async (req: Request, res: Response) => {
  // A body that is not a JSON object with two string IDs has no valid IDs.
  const { repairId, sensorId }: { repairId?: unknown; sensorId?: unknown } = req.body ?? {};
  if (!validId(repairId) || !validId(sensorId)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  await repair(repairId).start(sensorId);
  res.status(202).json({ repairId });
});

app.get("/actor-repairs/:id", async (req: Request<{ id: string }>, res: Response) => {
  const { id } = req.params;
  if (!validId(id)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  const view = await repair(id).getStatus();
  // A repair that was never started has no stage.
  if (view.stage === "NONE") {
    res.status(404).json({ error: "REPAIR_NOT_FOUND" });
    return;
  }
  res.json(view);
});

app.post("/actor-repairs/:id/inspection", async (req: Request<{ id: string }>, res: Response) => {
  const { id } = req.params;
  if (!validId(id)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  // The actor decides: a business refusal is a return value, not an error.
  const inspection = await repair(id).passInspection();
  if (!inspection.ok) {
    res.status(409).json({ error: inspection.reason });
    return;
  }
  res.status(202).json({ repairId: id });
});

// One error handler for every route: Express 5 passes errors thrown in async handlers here.
// A body that cannot be parsed (malformed JSON, too large) has no valid IDs. The SDK's own parser
// runs before the route, so such a body arrives here instead of the route: start requests answer
// INVALID_ID, and an inspection request has no body to read, so its ID decides. Anything else is
// a failed actor call and becomes the agreed 500.
const isBodyError = (err: { type?: string }): boolean =>
  err instanceof SyntaxError || (typeof err.type === "string" && err.type.startsWith("entity."));

app.use((err: Error & { type?: string }, req: Request, res: Response, next: NextFunction) => {
  if (res.headersSent) {
    return next(err);
  }
  if (isBodyError(err) && req.method === "POST" && /^\/actor-repairs(\/[^/]+\/inspection)?\/?$/.test(req.path)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  console.warn(`sensor-grid actor call failed: ${err.message}`);
  res.status(500).json({ error: "ACTOR_CALL_FAILED" });
});

// Start the server: init connects the actor runtime, registering tells the sidecar that this app
// hosts HullRepair actors, and start begins taking calls.
await server.actor.init();
await server.actor.registerActor(HullRepair);
await server.start();
