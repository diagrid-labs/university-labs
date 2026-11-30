import { performance } from "node:perf_hooks";
import { setTimeout as sleep } from "node:timers/promises";
import { ActorId, ActorProxyBuilder, DaprServer } from "@dapr/dapr";
import express, { type NextFunction, type Request, type Response } from "express";
import { CargoHold, MAX_COUNT, type CargoHoldApi } from "./actors.ts";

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
// calls fail with "stream is not readable"), and only the route that reads a body gets it below.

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

const FRENZY_CALLS = 100;
const STATE_STORE = "statestore";

// The direct path stores the counter as a plain number, and the State API may hand it back as a
// number or as a string, so read it either way.
const readCounter = async (key: string): Promise<number> =>
  Number(await server.client.state.get(STATE_STORE, key));

// 100 crates are loaded at the same time, in one of two ways. The caller picks with ?mode=.
app.post("/holds/:id/frenzy", async (req: Request<{ id: string }>, res: Response) => {
  const { id } = req.params;
  if (!validId(id)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  const mode = req.query.mode;
  if (mode !== "actor" && mode !== "direct") {
    res.status(400).json({ error: "INVALID_MODE" });
    return;
  }

  let actual: number;
  let elapsedMs: number;
  if (mode === "actor") {
    // The lesson: Dapr queues the calls per actor ID and runs them one at a time, so each
    // addCrates reads and writes without another call in between. All 100 land. The price is in
    // durationMs: a single busy actor ID is a bottleneck.
    const target = hold(id);
    await target.emptyHold();

    const started = performance.now();
    await Promise.all(Array.from({ length: FRENZY_CALLS }, () => target.addCrates(1)));
    elapsedMs = performance.now() - started;

    actual = await target.getCrates();
  } else {
    // The same read-modify-write, straight against the State API: no actor, no ETag.
    const key = `frenzy-${id}`;
    await server.client.state.save(STATE_STORE, [{ key, value: 0 }]);

    const loadOneCrate = async (): Promise<void> => {
      const value = await readCounter(key);
      // Stands in for the real work a handler does between its read and its write (a price
      // lookup, a validation call). Every task reads before any task writes, so the writes
      // overwrite each other and the count ends far below 100.
      await sleep(20);
      await server.client.state.save(STATE_STORE, [{ key, value: value + 1 }]);
    };

    const started = performance.now();
    await Promise.all(Array.from({ length: FRENZY_CALLS }, loadOneCrate));
    elapsedMs = performance.now() - started;

    actual = await readCounter(key);
  }

  const durationMs = Math.round(elapsedMs);
  console.log(
    `operations frenzy ${id} mode=${mode} expected=${FRENZY_CALLS} actual=${actual} durationMs=${durationMs}`,
  );
  res.json({ mode, expected: FRENZY_CALLS, actual, durationMs });
});

// One error handler for every route: Express 5 passes errors thrown in async handlers here.
// A body that express.json() cannot parse or accept (malformed JSON, too large) is a bad count
// on the crates route. Anything else is a failed actor call and becomes the agreed 500.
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
  console.warn(`operations actor call failed: ${err.message}`);
  res.status(500).json({ error: "ACTOR_CALL_FAILED" });
});

// Start the server: init connects the actor runtime, registering tells the sidecar that this app
// hosts CargoHold actors, and start begins taking calls.
await server.actor.init();
await server.actor.registerActor(CargoHold);
await server.start();
