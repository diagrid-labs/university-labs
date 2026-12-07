import { ActorId, ActorProxyBuilder, DaprServer } from "@dapr/dapr";
import express, { type NextFunction, type Request, type Response } from "express";
import {
  HullSensor,
  SensorHub,
  validReading,
  validVersion,
  type HullSensorApi,
  type SensorHubApi,
} from "./actors.ts";

const app = express();

// The server hosts the actors: it adds the routes the sidecar calls to this Express app. The
// client options say where the sidecar is, and the actor options tell Dapr how to run the sensors.
const server = new DaprServer({
  serverHost: "127.0.0.1",
  serverPort: "5601",
  serverHttp: app,
  clientOptions: {
    daprHost: "127.0.0.1",
    daprPort: "3560",
    actor: {
      // These are Go durations such as "15s", not ISO 8601 ones.
      // Dapr deactivates a sensor that has had no calls for 15 seconds. Its state stays in the store.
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

// Sensor IDs are lowercase letters, digits and dashes, at most 40 characters. JavaScript's "$"
// also matches before a trailing newline, so that is ruled out separately to make the match
// cover the whole ID.
const validId = (id: string): boolean => /^[a-z0-9-]{1,40}$/.test(id) && !id.includes("\n");

// There is no new HullSensor() here. The proxy only names the actor type and the ID, and Dapr
// finds (or activates) that actor and sends it the call.
const sensors = new ActorProxyBuilder<HullSensorApi>(HullSensor, server.client);
const sensor = (id: string): HullSensorApi => sensors.build(new ActorId(id));

app.post("/sensors/:id/readings", async (req: Request<{ id: string }>, res: Response) => {
  const { id } = req.params;
  if (!validId(id)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  // A body that is not a JSON object with a numeric hullTempC ("95", {}, an array) has no valid
  // reading. validReading takes only a JSON number, so a string is refused instead of converted.
  const hullTempC: unknown = req.body?.hullTempC;
  if (!validReading(hullTempC)) {
    res.status(400).json({ error: "INVALID_READING" });
    return;
  }
  res.json(await sensor(id).recordReading(hullTempC));
});

app.get("/sensors/:id", async (req: Request<{ id: string }>, res: Response) => {
  const { id } = req.params;
  if (!validId(id)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  // Calling a sensor that was never loaded activates it, and it has no reading yet.
  res.json(await sensor(id).getStatus());
});

// A rollout without a version installs 2.4.
const DEFAULT_VERSION = "2.4";

const hubs = new ActorProxyBuilder<SensorHubApi>(SensorHub, server.client);
const hub = (id: string): SensorHubApi => hubs.build(new ActorId(id));

// The call answers after the whole rollout, about 9 seconds: the hub installs the three nodes one
// after the other.
app.post("/hubs/:id/rollout", async (req: Request<{ id: string }>, res: Response) => {
  const { id } = req.params;
  if (!validId(id)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  // A missing or null version (no body, {}) is the default. Anything else must be a string that
  // looks like 2.4, so a number or an empty string is INVALID_VERSION.
  const version: unknown = req.body?.version ?? DEFAULT_VERSION;
  if (!validVersion(version)) {
    res.status(400).json({ error: "INVALID_VERSION" });
    return;
  }
  res.json(await hub(id).rolloutFirmware(version));
});

app.get("/hubs/:id", async (req: Request<{ id: string }>, res: Response) => {
  const { id } = req.params;
  if (!validId(id)) {
    res.status(400).json({ error: "INVALID_ID" });
    return;
  }
  res.json(await hub(id).getFirmware());
});

// One error handler for every route: Express 5 passes errors thrown in async handlers here.
// A body that cannot be parsed (malformed JSON, too large) is an invalid reading. The SDK's own
// parser runs before the route, so such a body can arrive here before the route's ID check:
// check the ID again so INVALID_ID still wins. Anything else is a failed actor call and becomes
// the agreed 500.
const isBodyError = (err: { type?: string }): boolean =>
  err instanceof SyntaxError || (typeof err.type === "string" && err.type.startsWith("entity."));

app.use((err: Error & { type?: string }, req: Request, res: Response, next: NextFunction) => {
  if (res.headersSent) {
    return next(err);
  }
  const readings = req.method === "POST" ? /^\/sensors\/([^/]+)\/readings\/?$/.exec(req.path) : null;
  if (isBodyError(err) && readings) {
    res.status(400).json({ error: validId(readings[1]) ? "INVALID_READING" : "INVALID_ID" });
    return;
  }
  const rollout = req.method === "POST" ? /^\/hubs\/([^/]+)\/rollout\/?$/.exec(req.path) : null;
  if (isBodyError(err) && rollout) {
    res.status(400).json({ error: validId(rollout[1]) ? "INVALID_VERSION" : "INVALID_ID" });
    return;
  }
  console.warn(`sensor-grid actor call failed: ${err.message}`);
  res.status(500).json({ error: "ACTOR_CALL_FAILED" });
});

// Start the server: init connects the actor runtime, registering tells the sidecar that this app
// hosts HullSensor and SensorHub actors, and start begins taking calls.
await server.actor.init();
await server.actor.registerActor(HullSensor);
await server.actor.registerActor(SensorHub);
await server.start();
