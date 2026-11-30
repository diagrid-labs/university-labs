import { ActorId, ActorProxyBuilder, DaprServer } from "@dapr/dapr";
import express, { type NextFunction, type Request, type Response } from "express";
import { LifeSupport, type LifeSupportApi } from "./actors.ts";

const app = express();

// The server hosts the actors: it adds the routes the sidecar calls to this Express app. The
// client options say where the sidecar is, and the actor options tell Dapr how to run the actors.
const server = new DaprServer({
  serverHost: "127.0.0.1",
  serverPort: "5401",
  serverHttp: app,
  clientOptions: {
    daprHost: "127.0.0.1",
    daprPort: "3540",
    actor: {
      // These are Go durations such as "15s", not ISO 8601 ones.
      // Dapr deactivates an actor that has had no calls for 15 seconds. Its state stays in the
      // store. A timer's firings count as activity, so a deck with a running timer stays active.
      actorIdleTimeout: "15s",
      // When an actor moves to another app instance, Dapr waits up to 10 seconds for its
      // running call to finish before it moves it.
      drainOngoingCallTimeout: "10s",
      drainRebalancedActors: true,
    },
  },
});

// The input rule, the same in every language of the track. The routes check it before they call
// an actor. JavaScript's "$" also matches before a trailing newline, so that is ruled out
// separately to make the match cover the whole ID.
const validId = (id: string): boolean => /^[a-z0-9-]{1,32}$/.test(id) && !id.includes("\n");

// There is no new LifeSupport() here. The proxy only names the actor type and the ID, and Dapr
// finds (or activates) that actor and sends it the call.
const decks = new ActorProxyBuilder<LifeSupportApi>(LifeSupport, server.client);
const deck = (id: string): LifeSupportApi => decks.build(new ActorId(id));

// None of these routes reads a body, so there is no body parser here.
app.post("/life-support/:id/start", async (req: Request<{ id: string }>, res: Response) => {
  const { id } = req.params;
  if (!validId(id)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  await deck(id).start();
  res.status(202).end();
});

app.post("/life-support/:id/stop", async (req: Request<{ id: string }>, res: Response) => {
  const { id } = req.params;
  if (!validId(id)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  await deck(id).stop();
  res.status(204).end();
});

app.get("/life-support/:id", async (req: Request<{ id: string }>, res: Response) => {
  const { id } = req.params;
  if (!validId(id)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  const { airChecks, scrubberCycles } = await deck(id).getStatus();
  res.json({ deckId: id, airChecks, scrubberCycles });
});

// One error handler for every route: Express 5 passes errors thrown in async handlers here.
// A failed actor call becomes the agreed 500.
app.use((err: Error, _req: Request, res: Response, next: NextFunction) => {
  if (res.headersSent) {
    return next(err);
  }
  console.warn(`operations actor call failed: ${err.message}`);
  res.status(500).json({ error: "ACTOR_CALL_FAILED" });
});

// Start the server: init connects the actor runtime, registering tells the sidecar that this app
// hosts LifeSupport actors, and start begins taking calls.
await server.actor.init();
await server.actor.registerActor(LifeSupport);
await server.start();
