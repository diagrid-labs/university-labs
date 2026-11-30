import { ActorId, ActorProxyBuilder, DaprServer } from "@dapr/dapr";
import express, { type NextFunction, type Request, type Response } from "express";
import { CargoHold, MAX_COUNT, Quartermaster, type CargoHoldApi, type QuartermasterApi } from "./actors.ts";

const app = express();

// The server hosts the actors: it adds the routes the sidecar calls to this Express app. The
// client options say where the sidecar is, and the actor options tell Dapr how to run the holds.
const server = new DaprServer({
  serverHost: "127.0.0.1",
  serverPort: "5401",
  serverHttp: app,
  clientOptions: {
    daprHost: "127.0.0.1",
    daprPort: "3540",
    actor: {
      // These are Go durations such as "15s", not ISO 8601 ones.
      // Dapr deactivates a hold that has had no calls for 15 seconds. Its state stays in the store.
      actorIdleTimeout: "15s",
      // When an actor moves to another app instance, Dapr waits up to 10 seconds for its
      // running call to finish before it moves it.
      drainOngoingCallTimeout: "10s",
      drainRebalancedActors: true,
    },
  },
});

// The DaprServer constructor already added its own JSON body parser to `app`. express.json() must
// come after it (it skips a body that is already read, whereas placed first it makes the actor
// calls fail with "stream is not readable"), and only the routes that read a body get it below.

// The input rules, the same in every language of the track. The routes check them before they
// call an actor. MAX_COUNT comes from actors.ts, because the actors check the count too.
// JavaScript's "$" also matches before a trailing newline, so that is ruled out separately to make
// the match cover the whole ID.
const validId = (id: string): boolean => /^[a-z0-9-]{1,32}$/.test(id) && !id.includes("\n");

// A count is a whole number from 1 to 1000. A string such as "5" or a float such as 2.5 is not.
const validCount = (count: unknown): count is number =>
  Number.isInteger(count) && (count as number) >= 1 && (count as number) <= MAX_COUNT;

// There is no new CargoHold() here. The proxy only names the actor type and the ID, and Dapr
// finds (or activates) that actor and sends it the call.
const holds = new ActorProxyBuilder<CargoHoldApi>(CargoHold, server.client);
const hold = (id: string): CargoHoldApi => holds.build(new ActorId(id));

// Only this route reads a body, so only this route parses JSON. The ID is checked first, as its own
// step before express.json(), so a bad ID is reported as INVALID_ID even when the body is bad too.
app.post(
  "/holds/:id/crates",
  (req: Request<{ id: string }>, res: Response, next: NextFunction) => {
    if (!validId(req.params.id)) {
      res.status(400).json({ error: "INVALID_ID" });
      return;
    }
    next();
  },
  express.json(),
  async (req: Request<{ id: string }>, res: Response) => {
    const { id } = req.params;
    const count: unknown = req.body?.count;
    if (!validCount(count)) {
      res.status(400).json({ error: "INVALID_COUNT" });
      return;
    }
    res.json({ holdId: id, crates: await hold(id).addCrates(count) });
  },
);

app.get("/holds/:id", async (req: Request<{ id: string }>, res: Response) => {
  const { id } = req.params;
  if (!validId(id)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  // Calling a hold that was never loaded activates it, and it starts with 0 crates.
  res.json({ holdId: id, crates: await hold(id).getCrates() });
});

// The quartermaster is one actor with a fixed ID. Every transfer goes through it.
const QUARTERMASTER_ID = "meridian";
const quartermaster = new ActorProxyBuilder<QuartermasterApi>(Quartermaster, server.client).build(
  new ActorId(QUARTERMASTER_ID),
);

// Like the crates route, this one reads a body, so it gets its own parser. A body that isn't a
// JSON object (malformed JSON, an array) has no fields, so it fails the first check: INVALID_ID.
app.post("/transfers", express.json(), async (req: Request, res: Response) => {
  // The checks run in this order, the same in every language: the from ID, the to ID, the
  // count, then from = to. Each field is checked on its own, whatever the others hold.
  const { from, to, count } = (req.body ?? {}) as Record<string, unknown>;
  if (typeof from !== "string" || !validId(from) || typeof to !== "string" || !validId(to)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  if (!validCount(count)) {
    res.status(400).json({ error: "INVALID_COUNT" });
    return;
  }
  if (from === to) {
    res.status(400).json({ error: "SAME_HOLD" });
    return;
  }

  // The route calls only the quartermaster. The quartermaster calls the holds itself.
  const result = await quartermaster.transfer({ from, to, count });
  if (!result.ok) {
    // A refusal is a return value, not an exception, so it is a 409 and not the 500 of the
    // error middleware.
    res.status(409).json({ error: result.reason });
    return;
  }
  res.json({
    transfers: result.transfers,
    from: { holdId: from, crates: result.fromCrates },
    to: { holdId: to, crates: result.toCrates },
  });
});

app.get("/quartermaster", async (_req: Request, res: Response) => {
  res.json({ transfers: await quartermaster.getTransfers() });
});

// One error handler for every route: Express 5 passes errors thrown in async handlers here.
// A body that express.json() cannot parse or accept (malformed JSON, too large) is a bad count
// on the crates route and a bad ID on the transfers route. Anything else is a failed actor call
// and becomes the agreed 500.
const isBodyError = (err: { type?: string }): boolean =>
  err instanceof SyntaxError || (typeof err.type === "string" && err.type.startsWith("entity."));

app.use((err: Error & { type?: string }, req: Request, res: Response, next: NextFunction) => {
  if (res.headersSent) {
    return next(err);
  }
  // The SDK's own body parser runs before the route, so a bad body can arrive here before the
  // route's ID check. Check the ID again so INVALID_ID still wins.
  const crates = req.method === "POST" ? /^\/holds\/([^/]+)\/crates\/?$/.exec(req.path) : null;
  if (isBodyError(err) && crates) {
    res.status(400).json({ error: validId(crates[1]) ? "INVALID_COUNT" : "INVALID_ID" });
    return;
  }
  // A transfer body that can't be parsed has no fields, so it is an invalid ID.
  if (isBodyError(err) && req.method === "POST" && /^\/transfers\/?$/.test(req.path)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  console.warn(`operations actor call failed: ${err.message}`);
  res.status(500).json({ error: "ACTOR_CALL_FAILED" });
});

// Start the server: init connects the actor runtime, registering tells the sidecar that this app
// hosts CargoHold and Quartermaster actors, and start begins taking calls.
await server.actor.init();
await server.actor.registerActor(CargoHold);
await server.actor.registerActor(Quartermaster);
await server.start();
