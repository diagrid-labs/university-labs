# Dapr Workflows and Actors demos

Demo apps for the Dapr University Workflows and Actors track, in .NET, Python, Java and TypeScript. The story: the *ISV Meridian* crosses the **Tessaly Drift**, a micrometeorite field. A new system, **`sensor-grid`**, runs one `HullSensor` actor per sensor node on the hull (`node-a1`, `node-a2`, `node-a3`). The ship's **`engineering`** console, the same system as in the Workflow 101 track, runs the workflows that test, update and repair those nodes.

Both actors and workflows are stateful, both survive a restart, both have timers and both have an ID per instance. The track is about choosing between them, and the idea it keeps coming back to is short: **an actor is a thing, a workflow is a process.** A hull sensor exists, holds its state and keeps reporting. A firmware rollout starts, runs through its steps and ends. Each demo shows one consequence of that:

1. **A thing and a process:** an actor stays around and holds its current state. A workflow runs to an end and keeps the history of what happened. Dapr runs workflows on actors.
2. **Crash halfway:** a multi-step operation done by actors stops half done after a crash, and nothing resumes it. A workflow resumes after the last completed step and finishes.
3. **The telemetry firehose:** a workflow pays for durability on every step, because it writes and keeps a history. For a stream of small, frequent updates to one thing, an actor keeps only the current value.
4. **Waiting:** waiting for a timer and a person works with actor reminders, but you write the state machine yourself. A workflow does it in straight-line code and shows what it is waiting on.
5. **Better together:** the actor notices, the workflow runs the process, and the actor's state guards against doing it twice.

Every demo runs two apps from one `dapr.yaml`: `sensor-grid`, which hosts the actors, and `engineering`, which hosts the workflows. In Demos 2, 3 and 5 one app calls the other, always through its own sidecar.

In Instruqt the sandbox setup script prepares everything below for you. Use this guide to run the demos on your own machine.

## Prerequisites

- [Dapr CLI](https://docs.dapr.io/getting-started/install-dapr-cli/) 1.19.1 and Dapr runtime 1.19.2, installed with `dapr init --runtime-version 1.19.2` (Docker required). The demos keep actor state and workflow history in the Redis container that `dapr init` starts, and the reminders and durable timers in the Scheduler container it starts.
- The `docker` CLI, which the clean start and Demo 3 use to read and delete keys in the Redis container, and [`jq`](https://jqlang.org/), which Demo 1 uses to read the sidecar's metadata
- For the [smoke tests](#smoke-tests) only: `lsof`, which the scripts use to stop the demo apps, and `python3`, which they use to read the JSON answers (they use `jq` too)
- The runtime for the language you want to run:
  - .NET SDK 10
  - Python 3.12 or later with [uv](https://docs.astral.sh/uv/)
  - Java 17 with Maven (the Java demos use Spring Boot 4.0.8)
  - Node.js 24. Run `npm ci` once in each TypeScript demo's `sensor-grid` and `engineering` folders before the first `dapr run`. It installs the exact versions in the committed `package-lock.json`.

The shell commands below assume a POSIX shell (Git Bash, WSL, macOS or Linux). The track itself runs on a Linux sandbox.

## Ports

Every demo uses the same app IDs and ports in every language, so run one demo at a time:

| App | App port | Dapr HTTP port | Dapr gRPC port |
|---|---|---|---|
| `sensor-grid` | 5601 | 3560 | 50360 |
| `sensor-grid` (.NET only, actor channel) | 5602 | | |
| `engineering` | 5301 | 3530 | 50330 |

`engineering` keeps the ports it has in the Workflow 101 track, so don't run that track's demos at the same time.

You call the `sensor-grid` endpoints on 5601 in every language. In Python, Java and TypeScript the sidecar also calls the actors on 5601: the SDK adds its own routes to the same web server. .NET is the exception. The .NET SDK (`Dapr.Actors.Next`) gets its actor calls over a gRPC stream that the app opens to the sidecar, and the sidecar needs an HTTP/2 channel to the app for that. So the .NET `SensorGrid` app listens on a second port, 5602, and its `dapr.yaml` entry sets `appPort: 5602` and `appProtocol: grpc`. Both ports are set in `SensorGrid/appsettings.json`. Everything you do with `curl` stays on 5601.

The actor and workflow SDKs talk to their sidecar over gRPC, which is why each `dapr.yaml` also sets the gRPC ports.

## Clean start and clean-up

Every demo, in every language, uses the app IDs `sensor-grid` and `engineering`. Actor state, reminders and workflow history are stored per app ID, so whatever one run leaves behind is still there in the next run, or in another language. Clean up in two parts.

**1. Actor state and reminders, with the demo stopped.** Before you start a demo:

1. Stop the demo that is running, with Ctrl+C.
2. Wait for the shell prompt to return. The sidecars and the apps take a few seconds to stop (Java takes longest), and a demo started too early fails because its ports are still in use.
3. Run these two commands:

   ```bash
   # Run with the demo stopped: a running actor keeps its state in memory and writes it back.
   docker exec dapr_redis sh -c "redis-cli --scan --pattern 'sensor-grid||*' | xargs -r redis-cli DEL"
   dapr scheduler delete-all actor/HullRepair
   ```

The first command deletes the `sensor-grid` app's keys, and only those, so other tracks' data in the same Redis is safe. The second deletes the Demo 4 reminders from the Scheduler. `bash tests/workflows-actors/purge.sh` runs the same two commands, and refuses to run while a demo is still up.

**2. Workflows, while the demo still runs.** A workflow that is still running when you stop a demo is picked up again by the next `engineering` app you start, even one from another demo that doesn't have that workflow. So each demo below ends with a clean-up step. It uses the Dapr CLI's `dapr workflow` commands, which talk to the running sidecar:

```bash
# List every workflow of the engineering app and its status.
dapr workflow list -a engineering
# Terminate each one of this demo that is still RUNNING, for example a repair waiting for its inspection:
dapr workflow terminate repair-002 -a engineering
# Remove the history of a finished workflow.
dapr workflow purge repair-002 -a engineering
```

Only terminate workflows that are still running. Terminate is asynchronous: if a purge right after it fails, wait a second and run it again. `dapr workflow purge --all -a engineering` removes the history of every finished `engineering` workflow, including those of the Workflow 101 track, because both tracks use the same app ID.

Demo 2 has steps where you restart the apps **without** the clean start. That is on purpose, and the steps say so.

## The demos

| Demo | .NET folder | Python, Java and TypeScript folder | What it shows |
|---|---|---|---|
| 1 | `Demo1-ThingAndProcess` | `demo1-thing-and-process` | A `HullSensor` actor holds its current reading and is still there after it is deactivated. A diagnostics workflow runs three checks and ends. `engineering` has actors too. |
| 2 | `Demo2-CrashHalfway` | `demo2-crash-halfway` | A firmware rollout to three nodes, crashed after the first node. The actor rollout leaves a mixed fleet. The workflow rollout finishes after the restart. |
| 3 | `Demo3-TelemetryFirehose` | `demo3-telemetry-firehose` | 100 readings as 100 actor calls, then as 100 workflows. The actor keeps 2 keys, the workflows leave 800. |
| 4 | `Demo4-Waiting` | `demo4-waiting` | The same hull repair, with a cure time and an inspection, as a `HullRepair` actor with reminders and as a workflow with a timer and an external event. |
| 5 | `Demo5-BetterTogether` | `demo5-better-together` | A hot reading makes the `HullSensor` actor start a repair workflow, and the workflow hands the sensor back when it is done. |

Folder names follow each language's conventions: .NET uses PascalCase (`Demo1-ThingAndProcess/SensorGrid`), Python, Java and TypeScript use kebab-case (`demo1-thing-and-process/sensor-grid`), and their app folders are named after the app IDs.

Every demo runs the same way. Do the [clean start](#clean-start-and-clean-up), then pick the folder for your language and the demo you want, for example Demo 1:

```bash
cd workflows-actors/dotnet/Demo1-ThingAndProcess   # Python: workflows-actors/python/demo1-thing-and-process, Java: workflows-actors/java/demo1-thing-and-process, TypeScript: workflows-actors/typescript/demo1-thing-and-process
dapr run -f .
```

Stop it with Ctrl+C, which stops both apps and both sidecars. Run the `curl` commands in a second terminal. The first run of a Java demo is slow while Maven downloads dependencies.

Each language's `resources/statestore.yaml` points at the `dapr init` Redis and sets `actorStateStore: "true"`. Both apps load it. `sensor-grid` needs the flag for its actors, and `engineering` needs it because Dapr runs workflows on actors. The sidecars need that Redis container to start. If Redis isn't running, a sidecar exits with `Failed to init component statestore` in its log. Start it with `docker start dapr_redis` and run the demo again.

### Errors and logs

All demos check their input the same way before they call an actor or start a workflow:

- An ID (`sensorId`, `hubId`, `runId`, `rolloutId`, `repairId`) is lowercase letters, digits and dashes, at most 40 characters. Anything else answers `400 {"error":"INVALID_ID"}`.
- `hullTempC` is a JSON number from -273 to 2000. A missing reading, a string such as `"95"` or a body that isn't JSON answers `400 {"error":"INVALID_READING"}`.
- `version` looks like `2.4`. Anything else answers `400 {"error":"INVALID_VERSION"}`.
- `mode` is `actor` or `workflow`. Anything else answers `400 {"error":"INVALID_MODE"}`.

When an actor call fails, a `sensor-grid` endpoint answers `500 {"error":"ACTOR_CALL_FAILED"}` and the app logs a warning that starts with `sensor-grid actor call failed:`. When a workflow call fails, an `engineering` endpoint answers `500 {"error":"WORKFLOW_ERROR"}` and logs a warning that starts with `engineering workflow call failed:`. A workflow ID that doesn't exist answers `404`, for example `{"error":"ROLLOUT_NOT_FOUND"}`.

The apps log the same lines in every language. Each language adds its own prefix (`INFO:sensor-grid:` in Python, a timestamp and logger name in Java, `info: <class>` on the line above in .NET), and the TypeScript workflow SDK also logs a few lines of its own for every workflow step. The expected output below shows the lines without those extras.

JSON numbers can look different per language: .NET and TypeScript write `42` and `-42`, Python and Java write `42.0` for a decimal value. The log lines always show readings with one decimal.

### Demo 1: a thing and a process

`sensor-grid` hosts the `HullSensor` actor. Each sensor ID, such as `node-a1`, is one actor with two pieces of state: `lastReading`, the latest hull temperature, and `readings`, how many it has had. `engineering` hosts `DiagnoseSensorWorkflow`, a sensor self-test: three activities of about a second each, run one after the other, `CheckPowerActivity`, `CheckSignalActivity` and `CheckCalibrationActivity`. They return fixed values, and the workflow decides the verdict. In this demo the two apps don't call each other.

| App | Method and route | What it does |
|---|---|---|
| `sensor-grid` | `POST /sensors/{sensorId}/readings` | Calls `RecordReading` on that sensor. Body: `{"hullTempC": 41.5}`. Answers `200 {"sensorId": "node-a1", "lastReading": 41.5, "readings": 1}`. |
| `sensor-grid` | `GET /sensors/{sensorId}` | Calls `GetStatus`. Answers the same shape. A sensor that never reported answers `lastReading: null, readings: 0`. |
| `engineering` | `POST /diagnostics` | Starts `DiagnoseSensorWorkflow`. Body: `{"runId": "diag-001", "sensorId": "node-a1"}`. Both fields are optional: `runId` defaults to a generated ID such as `diag-3f9c2a1b`, `sensorId` to `node-a1`. `runId` becomes the workflow instance ID. Answers `202 {"runId": "diag-001"}`. |
| `engineering` | `GET /diagnostics/{runId}` | Answers `{"runId": …, "status": …, "output": …}`. `status` is `RUNNING`, `COMPLETED`, `FAILED`, `TERMINATED` or `SUSPENDED`, and `output` is `null` until the workflow completes. An unknown ID answers `404 {"error":"DIAGNOSTICS_NOT_FOUND"}`. |

**The thing.** Run the demo, then send `node-a1` three readings and read it:

```bash
curl -s -X POST http://localhost:5601/sensors/node-a1/readings -H 'Content-Type: application/json' -d '{"hullTempC": 41.5}'
curl -s -X POST http://localhost:5601/sensors/node-a1/readings -H 'Content-Type: application/json' -d '{"hullTempC": 41.0}'
curl -s -X POST http://localhost:5601/sensors/node-a1/readings -H 'Content-Type: application/json' -d '{"hullTempC": 42.0}'
curl -s http://localhost:5601/sensors/node-a1
```

```json
{"sensorId":"node-a1","lastReading":41.5,"readings":1}
{"sensorId":"node-a1","lastReading":41,"readings":2}
{"sensorId":"node-a1","lastReading":42,"readings":3}
{"sensorId":"node-a1","lastReading":42,"readings":3}
```

That is the .NET output; Python and Java write `41.0` and `42.0`. `sensor-grid` logs:

```text
sensor-grid HullSensor node-a1 activated
sensor-grid HullSensor node-a1 reading 41.5, readings 1
sensor-grid HullSensor node-a1 reading 41.0, readings 2
sensor-grid HullSensor node-a1 reading 42.0, readings 3
```

**The process.** Run the diagnostics on `node-a1`, and read the run right away and again after about 3 seconds:

```bash
curl -s -X POST http://localhost:5301/diagnostics -H 'Content-Type: application/json' -d '{"runId": "diag-001", "sensorId": "node-a1"}'
curl -s http://localhost:5301/diagnostics/diag-001
```

```json
{"runId":"diag-001"}
{"runId":"diag-001","status":"RUNNING","output":null}
```

```bash
curl -s http://localhost:5301/diagnostics/diag-001
```

```json
{"runId":"diag-001","status":"COMPLETED","output":{"sensorId":"node-a1","power":"OK","signalDb":-42,"calibrationDrift":0.4,"verdict":"PASS"}}
```

`engineering` logs one line per check, then the verdict:

```text
engineering diag-001 power OK
engineering diag-001 signal -42 dB
engineering diag-001 calibration drift 0.4
engineering diag-001 verdict PASS
```

The verdict line comes from the workflow code. Dapr replays that code after every step, so the line is written with a replay-safe logger (or an "is replaying" check), and it shows up once.

**Still there, and over.** Now wait. About 15 seconds after its last call, the sensor is deactivated, which drops it from the app's memory:

```text
sensor-grid HullSensor node-a1 deactivated
```

Read the sensor and the diagnostics run again:

```bash
curl -s http://localhost:5601/sensors/node-a1
curl -s http://localhost:5301/diagnostics/diag-001
```

```json
{"sensorId":"node-a1","lastReading":42,"readings":3}
{"runId":"diag-001","status":"COMPLETED","output":{"sensorId":"node-a1","power":"OK","signalDb":-42,"calibrationDrift":0.4,"verdict":"PASS"}}
```

The log shows `sensor-grid HullSensor node-a1 activated` a second time. The sensor had no end: Dapr activated it again on the next call, with its state, and it takes the next reading as if nothing happened. The diagnostics run did end. It still answers `COMPLETED` with its output, but nothing runs any more: what is left is the record of what happened.

That is the difference in state too. The actor keeps its **current value**: the last reading and the count, overwritten on each call. The workflow keeps its **history**: Dapr saved each step as it happened, and the output is the result of those steps.

**Workflows run on actors.** Ask `engineering`'s sidecar what actor types it hosts:

```bash
curl -s http://localhost:3530/v1.0/metadata | jq .actorRuntime
```

```json
{
  "runtimeStatus": "RUNNING",
  "activeActors": [
    {
      "type": "dapr.internal.default.engineering.retentioner"
    },
    {
      "type": "dapr.internal.default.engineering.workflow"
    },
    {
      "type": "dapr.internal.default.engineering.activity"
    }
  ],
  "hostReady": true,
  "placement": "placement: connected"
}
```

Compare it with `sensor-grid`'s sidecar on port 3560, which lists the actor type in the app's code:

```bash
curl -s http://localhost:3560/v1.0/metadata | jq .actorRuntime.activeActors
```

```json
[
  {
    "type": "HullSensor",
    "count": 1
  }
]
```

`engineering` has no actor code, yet it has actor types. Dapr runs each workflow instance as an internal actor of the type `dapr.internal.default.engineering.workflow`, with the instance ID as the actor ID, and each activity call as an actor of the `...activity` type. (`...retentioner` is the actor that applies a retention policy, see [Where to go next](#where-to-go-next).) The engine does this inside the sidecar, and your app never sees those actors. The order of the types can change between runs, and `count` only appears while actors of that type are active, so right after a workflow completes the internal types have none. `engineering`'s sidecar doesn't list `HullSensor`: an app only reports the types it hosts. The [Dapr Dev Dashboard](https://docs.diagrid.io/develop/local-development/dev-dashboard/) hides the internal types on its Actors page unless you tick *Show internal*.

This is why both apps load the same `statestore` component with `actorStateStore: "true"`: `sensor-grid` keeps its actors' state there, and `engineering` keeps its workflows' history there.

**The keys.** List the keys both apps wrote, side by side:

```bash
docker exec dapr_redis redis-cli --scan --pattern 'sensor-grid||*' | sort
docker exec dapr_redis redis-cli --scan --pattern 'engineering||*||diag-001||*' | sort
```

Python, Java and TypeScript:

```text
sensor-grid||HullSensor||node-a1||lastReading
sensor-grid||HullSensor||node-a1||readings
```

.NET:

```text
sensor-grid||actors-next:HullSensor:node-a1:lastReading
sensor-grid||actors-next:HullSensor:node-a1:readings
```

Every language:

```text
engineering||dapr.internal.default.engineering.workflow||diag-001||customStatus
engineering||dapr.internal.default.engineering.workflow||diag-001||history-000000
engineering||dapr.internal.default.engineering.workflow||diag-001||history-000001
...
engineering||dapr.internal.default.engineering.workflow||diag-001||history-000011
engineering||dapr.internal.default.engineering.workflow||diag-001||metadata
```

The sensor's keys are its current state, one key per value. The workflow's keys are one `metadata` key, a `customStatus` key and one key per history event, and the workflow actor's ID is the run ID. Python, Java and TypeScript save actor state through the sidecar's actor state API, which builds the key with `||` between the app ID, the actor type, the actor ID and the state name. The .NET SDK, `Dapr.Actors.Next`, saves actor state through the regular State API with its own key format, `actors-next:<type>:<id>:<name>`, and the sidecar adds the app ID in front (see the [Actors track README](../actors/README.md#demo-1-cargo-holds)). The workflow keys look the same in every language, because the sidecar writes them.

**Clean up.** `diag-001` has finished, so purge it before you stop the demo:

```bash
dapr workflow purge diag-001 -a engineering
```

### Demo 2: crash halfway

`HullSensor` gets a `firmware` version (`2.3` until something installs another one) and an `InstallFirmware(version)` method. The install takes 3 seconds **inside the actor's turn**, then saves the version. Installing the version a sensor already has changes nothing, so the method is safe to run twice.

The demo rolls firmware 2.4 out to the three nodes of hull section A, two ways. Both ways call the same `InstallFirmware` on each node in turn, so only the orchestration differs:

- **The actor way:** a `SensorHub` actor, `hub-a`, calls `InstallFirmware` on `node-a1`, `node-a2` and `node-a3` through proxies, one after the other, then counts the rollout in its own state. The three nodes are fixed in code.
- **The workflow way:** `FirmwareRolloutWorkflow` in `engineering` calls `InstallFirmwareActivity` once per node, in sequence. The activity calls `InstallFirmware` on the `HullSensor` actor in `sensor-grid`, through an actor proxy in `engineering`. The actor call is in the activity and never in the workflow code, because Dapr replays the workflow code and would repeat the call.

| App | Method and route | What it does |
|---|---|---|
| `sensor-grid` | `POST /hubs/{hubId}/rollout` | Calls `RolloutFirmware` on the hub. Body: `{"version": "2.4"}` (the default if you leave it out). Takes about 9 seconds and answers `200 {"hubId": "hub-a", "version": "2.4", "sensors": [{"sensorId": "node-a1", "firmware": "2.4"}, …]}`. |
| `sensor-grid` | `GET /hubs/{hubId}` | Reads the firmware of the hub's three nodes: `{"hubId": "hub-a", "sensors": […]}`. |
| `engineering` | `POST /rollouts` | Starts `FirmwareRolloutWorkflow`. Body: `{"rolloutId": "rollout-001", "version": "2.4"}`. Both are optional: `rolloutId` defaults to a generated ID, `version` to 2.4. Answers `202 {"rolloutId": "rollout-001"}`. |
| `engineering` | `GET /rollouts/{rolloutId}` | Answers `{"rolloutId", "status", "output"}`. The output is `{"version": "2.4", "sensors": ["node-a1", "node-a2", "node-a3"]}`. An unknown ID answers `404 {"error":"ROLLOUT_NOT_FOUND"}`. |

Each node logs a line from the actor when its install is saved:

```text
sensor-grid HullSensor node-a1 firmware 2.4 installed
```

**1. Crash the actor rollout.** Do the clean start, run the demo, and check that all three nodes run 2.3:

```bash
curl -s http://localhost:5601/hubs/hub-a
```

```json
{"hubId":"hub-a","sensors":[{"sensorId":"node-a1","firmware":"2.3"},{"sensorId":"node-a2","firmware":"2.3"},{"sensorId":"node-a3","firmware":"2.3"}]}
```

Start the actor rollout:

```bash
curl -s -X POST http://localhost:5601/hubs/hub-a/rollout -H 'Content-Type: application/json' -d '{"version": "2.4"}'
```

**When `sensor-grid HullSensor node-a1 firmware 2.4 installed` appears, press Ctrl+C** in the terminal that runs the demo. That stops both apps and both sidecars while `node-a2` is installing. As the apps stop, the log can also show a `deactivated` line for each sensor. `curl` fails: depending on the language you get `{"error":"ACTOR_CALL_FAILED"}` or an empty reply. Wait for the shell prompt (Java takes about 6 seconds), and start the demo again **without the clean start**:

```bash
dapr run -f .
```

Wait about 10 seconds. Nothing happens: no install line, in this run or any later one. Read the hub:

```bash
curl -s http://localhost:5601/hubs/hub-a
```

```json
{"hubId":"hub-a","sensors":[{"sensorId":"node-a1","firmware":"2.4"},{"sensorId":"node-a2","firmware":"2.3"},{"sensorId":"node-a3","firmware":"2.3"}]}
```

A mixed fleet: `node-a1` runs 2.4 and the other two still run 2.3. Each actor turn is atomic, so `node-a2`, whose install was running, kept 2.3 rather than ending half installed. But nothing ties the three turns together. The hub's position in its loop lived only in memory, so nothing remembers that a rollout was running, and nothing will finish it.

**2. Crash the workflow rollout.** Start the workflow rollout, with the same version:

```bash
curl -s -X POST http://localhost:5301/rollouts -H 'Content-Type: application/json' -d '{"rolloutId": "rollout-001", "version": "2.4"}'
```

```json
{"rolloutId":"rollout-001"}
```

Press Ctrl+C at the same moment, when `sensor-grid HullSensor node-a1 firmware 2.4 installed` appears. (Installing 2.4 on `node-a1` again is harmless.) Wait for the shell prompt, start the demo again with `dapr run -f .`, and don't send another `curl`. Within a few seconds of the apps being ready, the `sensor-grid` log carries on:

```text
sensor-grid HullSensor node-a2 activated
sensor-grid HullSensor node-a2 firmware 2.4 installed
sensor-grid HullSensor node-a3 activated
sensor-grid HullSensor node-a3 firmware 2.4 installed
```

The workflow started again on its own: Dapr found `rollout-001` in the state store when `engineering` came back.

Check the rollout and the hub:

```bash
curl -s http://localhost:5301/rollouts/rollout-001
curl -s http://localhost:5601/hubs/hub-a
```

```json
{"rolloutId":"rollout-001","status":"COMPLETED","output":{"version":"2.4","sensors":["node-a1","node-a2","node-a3"]}}
{"hubId":"hub-a","sensors":[{"sensorId":"node-a1","firmware":"2.4"},{"sensorId":"node-a2","firmware":"2.4"},{"sensorId":"node-a3","firmware":"2.4"}]}
```

The workflow finished the rollout without being asked again, and it also finished what the actor rollout left half done. What happened:

- **Completed steps didn't run again.** Dapr saved the result of each finished activity in the workflow's history. After the restart it replayed the workflow code from that history and carried on with the first node that wasn't done. That usually skips `node-a1`. If the apps stopped before the result of the `node-a1` install was saved, `node-a1` installs again, which is harmless (see the note above).
- **The step that was running ran again.** The `node-a2` install hadn't reported back when the apps stopped, so it ran again after the restart. That is why `InstallFirmware` is idempotent.
- **A retry policy carries the activity across the restart.** Right after a restart the first attempt of the interrupted install can fail, because `sensor-grid` is still coming back. An activity that fails without a retry policy fails the whole workflow. `FirmwareRolloutWorkflow` calls the activity with a retry policy (up to 5 attempts, the first retry after 1 second, then twice as long each time), and the wait between attempts is a durable timer, so it survives the restart too.

To get the same result with actors, you would write it yourself: a stored progress marker, a reminder that retries, a way to skip the nodes that are done. That is a workflow engine. The actor way is still right for the per-node work: each `HullSensor` guards its own firmware, and the workflow uses it.

**Clean up.**

```bash
dapr workflow purge rollout-001 -a engineering
```

### Demo 3: the telemetry firehose

Crossing the Drift, `node-a1` sends 100 readings, one after the other, two ways. `sensor-grid` is the same as in Demo 1. `engineering` has the burst endpoint, because the workflow mode needs its workflow client:

| App | Method and route | What it does |
|---|---|---|
| `engineering` | `POST /sensors/{sensorId}/burst?mode=actor` | Sends 100 readings to the sensor, each a `RecordReading` call on the `HullSensor` actor in `sensor-grid`, each finished before the next. |
| `engineering` | `POST /sensors/{sensorId}/burst?mode=workflow` | Sends the same 100 readings, each as a new `RecordReadingWorkflow`, and waits for each workflow to complete before it starts the next. The workflow has one activity, `StoreReadingActivity`, which saves the reading under `last-reading-{sensorId}` with the State API. |

Both answer `{"mode": …, "readings": 100, "durationMs": …}`. Reading *i* (1 to 100) is `40 + (i % 5) * 0.5`, so the last one is 40.0. Both ways write one value per reading, and neither reads a value first. The readings go one at a time, so this demo is about the cost of one update, not about concurrency (the Actors track covers that).

Here is what to expect before you run it. The demo counts what each way writes and keeps in the state store:

- **The actor way keeps 2 keys:** `node-a1`'s last reading and its count.
- **The workflow way leaves 800 keys:** 8 per workflow (its `metadata`, its `customStatus` and six history events), and they stay until you purge the workflows. The purge removes all 800.

**1. The actor way.** Do the clean start, run the demo, then:

```bash
curl -s -X POST 'http://localhost:5301/sensors/node-a1/burst?mode=actor'
docker exec dapr_redis redis-cli --scan --pattern 'sensor-grid||*' | wc -l
curl -s http://localhost:5601/sensors/node-a1
```

```text
{"mode":"actor","readings":100,"durationMs":220}
2
{"sensorId":"node-a1","lastReading":40,"readings":100}
```

100 calls, and the actor still holds 2 keys: each call overwrote the same two values. (In .NET the keys use the `actors-next:` format from Demo 1.)

**2. The workflow way.**

```bash
curl -s -X POST 'http://localhost:5301/sensors/node-a1/burst?mode=workflow'
docker exec dapr_redis redis-cli --scan --pattern 'engineering||*||reading-*' | wc -l
```

```text
{"mode":"workflow","readings":100,"durationMs":1243}
800
```

The workflow instance IDs start with `reading-`, so the pattern counts only this burst's workflows. Look at the keys of one of them:

```bash
docker exec dapr_redis redis-cli --scan --pattern 'engineering||*||reading-*-100||*' | sort
```

```text
engineering||dapr.internal.default.engineering.workflow||reading-28fd5390-100||customStatus
engineering||dapr.internal.default.engineering.workflow||reading-28fd5390-100||history-000000
engineering||dapr.internal.default.engineering.workflow||reading-28fd5390-100||history-000001
engineering||dapr.internal.default.engineering.workflow||reading-28fd5390-100||history-000002
engineering||dapr.internal.default.engineering.workflow||reading-28fd5390-100||history-000003
engineering||dapr.internal.default.engineering.workflow||reading-28fd5390-100||history-000004
engineering||dapr.internal.default.engineering.workflow||reading-28fd5390-100||history-000005
engineering||dapr.internal.default.engineering.workflow||reading-28fd5390-100||metadata
```

That is the 100th reading's workflow. The part after `reading-` is a burst ID, which is different on every run, then the reading's number.

The six history events of one reading are the workflow starting, a marker each of the two times the workflow code ran, the activity being scheduled, the activity completing and the workflow completing. Every workflow writes this history, because that is what lets it resume after a crash. The State API key `engineering||last-reading-node-a1`, which the activity writes, is one more key, and it doesn't match the pattern.

**3. Purge.** The history stays until you remove it:

```bash
dapr workflow purge --all -a engineering
docker exec dapr_redis redis-cli --scan --pattern 'engineering||*||reading-*' | wc -l
```

```text
0
```

`purge --all` removes the history of every finished `engineering` workflow, including any left from the Workflow 101 track. A [retention policy](https://v1-19.docs.dapr.io/developing-applications/building-blocks/workflow/workflow-history-retention-policy/) can remove finished workflows' history for you.

**About `durationMs`.** `engineering` logs one line per burst:

```text
engineering burst node-a1 mode=actor readings=100 durationMs=220
engineering burst node-a1 mode=workflow readings=100 durationMs=1243
```

The workflow way does more work per reading: it starts a workflow, schedules an activity and writes its history. How long that takes depends on the machine and the language, so compare the keys, not the times. On some machines the two times are close.

None of this makes workflows a bad tool. A durable history is what a process with tens of steps needs, and 8 keys per workflow is a fair price for a rollout or a repair. It is the wrong price for every reading of a sensor that reports many times a second. Keep the current value in an actor, and start a workflow only for a reading that needs action. Demo 5 does exactly that.

### Demo 4: waiting

The same hull repair, two ways. A repair drone is dispatched (about 1 second), applies a patch (about 1 second), the sealant cures (**10 seconds**), and then the repair waits for Lieutenant Commander Dayo Okafor, the chief engineer, to pass the inspection. If nobody inspects within the timeout, the repair is escalated. Either way the last step restores the sensor, with the result `RESTORED` after an inspection or `ESCALATED` after the timeout. The timeout is 300 seconds; both apps read it from the environment variable `INSPECTION_TIMEOUT_SECONDS` when they start.

**The actor way** is a `HullRepair` actor in `sensor-grid`, one actor per repair, with the state `sensorId`, `stage` and `result`. It is a state machine you write yourself:

| Step | Moves the stage to |
|---|---|
| `Start` (the drone and the patch run in this turn) | `CURING`, and registers the reminder `CureComplete` (10 s) |
| Reminder `CureComplete` | `AWAITING_INSPECTION`, and registers the reminder `InspectionTimeout` (300 s) |
| `PassInspection`, only in `AWAITING_INSPECTION` | `COMPLETED`, `RESTORED`, and unregisters `InspectionTimeout` |
| Reminder `InspectionTimeout` | `COMPLETED`, `ESCALATED` |

**The workflow way** is `HullRepairWorkflow` in `engineering`, in straight-line code: `DispatchDroneActivity`, `ApplyPatchActivity`, a durable timer of 10 seconds, a wait for the external event `InspectionPassed` with a timeout, then `RestoreSensorActivity` with the result. It sets a custom status, `CURING` and then `AWAITING_INSPECTION`, so you can see where it waits.

| App | Method and route | What it does |
|---|---|---|
| `sensor-grid` | `POST /actor-repairs` | Calls `Start` on the `HullRepair` actor. Body: `{"repairId": "repair-001", "sensorId": "node-a2"}`. Answers `202 {"repairId": "repair-001"}` after about 2 seconds. |
| `sensor-grid` | `GET /actor-repairs/{repairId}` | Answers `{"repairId", "sensorId", "stage", "result"}`. A repair that was never started answers `404 {"error":"REPAIR_NOT_FOUND"}`. |
| `sensor-grid` | `POST /actor-repairs/{repairId}/inspection` | Calls `PassInspection`. Answers `202`, or `409 {"error":"NOT_AWAITING_INSPECTION"}` unless the stage is `AWAITING_INSPECTION`. |
| `engineering` | `POST /repairs` | Starts `HullRepairWorkflow` with the repair ID as the instance ID. Same body. Answers `202 {"repairId": "repair-002"}`. |
| `engineering` | `GET /repairs/{repairId}` | Answers `{"repairId", "status", "customStatus", "output"}`. An unknown ID answers `404 {"error":"REPAIR_NOT_FOUND"}`. |
| `engineering` | `POST /repairs/{repairId}/inspection` | Raises the event `InspectionPassed`. Answers `202`, or `409 {"error":"NOT_AWAITING_INSPECTION"}` when the workflow has finished. |

Both ways log the same steps, each with its own app ID in front:

```text
<app> repair-001 drone dispatched to node-a2
<app> repair-001 patch applied
<app> repair-001 sealant cured
<app> repair-001 inspection passed
<app> repair-001 node-a2 restored
```

**1. The actor repair.** Do the clean start, run the demo, then start the repair and read it:

```bash
curl -s -w ' %{http_code}\n' -X POST http://localhost:5601/actor-repairs -H 'Content-Type: application/json' -d '{"repairId": "repair-001", "sensorId": "node-a2"}'
curl -s http://localhost:5601/actor-repairs/repair-001
curl -s -w ' %{http_code}\n' -X POST http://localhost:5601/actor-repairs/repair-001/inspection
```

```text
{"repairId":"repair-001"} 202
{"repairId":"repair-001","sensorId":"node-a2","stage":"CURING","result":null}
{"error":"NOT_AWAITING_INSPECTION"} 409
```

The start answers after about 2 seconds, because the drone and the patch run inside the actor's turn.

The inspection came too early: the actor refuses it, because it only accepts an inspection in `AWAITING_INSPECTION`. About 10 seconds after the start, the `CureComplete` reminder fires and moves the stage on. Read the repair again, pass the inspection and read it once more:

```bash
curl -s http://localhost:5601/actor-repairs/repair-001
curl -s -w ' %{http_code}\n' -X POST http://localhost:5601/actor-repairs/repair-001/inspection
curl -s http://localhost:5601/actor-repairs/repair-001
```

```text
{"repairId":"repair-001","sensorId":"node-a2","stage":"AWAITING_INSPECTION","result":null}
{"repairId":"repair-001"} 202
{"repairId":"repair-001","sensorId":"node-a2","stage":"COMPLETED","result":"RESTORED"}
```

`sensor-grid` logs:

```text
sensor-grid repair-001 drone dispatched to node-a2
sensor-grid repair-001 patch applied
sensor-grid repair-001 sealant cured
sensor-grid repair-001 inspection passed
sensor-grid repair-001 node-a2 restored
```

**2. The workflow repair.** Start the workflow repair, read it, and read it again after about 10 seconds:

```bash
curl -s -w ' %{http_code}\n' -X POST http://localhost:5301/repairs -H 'Content-Type: application/json' -d '{"repairId": "repair-002", "sensorId": "node-a2"}'
curl -s http://localhost:5301/repairs/repair-002
```

```text
{"repairId":"repair-002"} 202
{"repairId":"repair-002","status":"RUNNING","customStatus":"CURING","output":null}
```

```bash
curl -s http://localhost:5301/repairs/repair-002
dapr workflow list -a engineering
```

```text
{"repairId":"repair-002","status":"RUNNING","customStatus":"AWAITING_INSPECTION","output":null}
NAME                ID          STATUS   CUSTOM STATUS          AGE
HullRepairWorkflow  repair-002  RUNNING  "AWAITING_INSPECTION"  14s
```

The start answers at once: the workflow runs in the background. `customStatus` can still be `null` if you read it in the first moment, before the workflow's first line has run.

The custom status says where the workflow is, and `dapr workflow list` shows it as `RUNNING`, with the same custom status. (The CLI prints the custom status as it is stored: .NET stores it as a JSON string, with quotes, the other languages without.) Pass the inspection and read it:

```bash
curl -s -w ' %{http_code}\n' -X POST http://localhost:5301/repairs/repair-002/inspection
curl -s http://localhost:5301/repairs/repair-002
```

```text
{"repairId":"repair-002"} 202
{"repairId":"repair-002","status":"COMPLETED","customStatus":"AWAITING_INSPECTION","output":{"repairId":"repair-002","sensorId":"node-a2","result":"RESTORED"}}
```

The custom status keeps the last value the workflow set; `status` and `output` say it is done.

`engineering` logs:

```text
engineering repair-002 drone dispatched to node-a2
engineering repair-002 patch applied
engineering repair-002 sealant cured
engineering repair-002 inspection passed
engineering repair-002 node-a2 restored
```

**An early inspection.** Start a third repair and pass its inspection right away, during the cure:

```bash
curl -s -w ' %{http_code}\n' -X POST http://localhost:5301/repairs -H 'Content-Type: application/json' -d '{"repairId": "repair-003", "sensorId": "node-a2"}'
curl -s -w ' %{http_code}\n' -X POST http://localhost:5301/repairs/repair-003/inspection
```

```text
{"repairId":"repair-003"} 202
{"repairId":"repair-003"} 202
```

About 12 seconds later, `GET /repairs/repair-003` answers `COMPLETED` with `"result":"RESTORED"`, and the log shows all five steps, `inspection passed` right after `sealant cured`.

The workflow accepts it. Dapr keeps an event that arrives before the workflow waits for it, and the wait returns at once when the workflow gets there. The actor way answered 409 to the same early call, because a hand-written state machine only knows the events its current stage expects. To keep an early inspection, you would store it in the actor's state and check it in `CureComplete`: more of the state machine you maintain.

**3. Compare the code.** Here is the actor, in .NET (`SensorGrid/HullRepairActor.cs`, trimmed):

```csharp
public async Task Start(string sensorId, CancellationToken cancellationToken = default)
{
    if (await Stage(cancellationToken) != NoStage) return;
    await Task.Delay(TimeSpan.FromSeconds(1), cancellationToken);   // dispatch the drone
    await Task.Delay(TimeSpan.FromSeconds(1), cancellationToken);   // apply the patch
    await State.SetAsync("sensorId", sensorId, cancellationToken);
    await State.SetAsync("stage", Curing, cancellationToken);
    await ScheduleOnce(nameof(CureComplete), CureTime, cancellationToken);
}

// Runs when the CureComplete reminder fires.
public async Task CureComplete(CancellationToken cancellationToken = default)
{
    if (await Stage(cancellationToken) != Curing) return;
    await State.SetAsync("stage", AwaitingInspection, cancellationToken);
    await ScheduleOnce(nameof(InspectionTimeout), InspectionWait, cancellationToken);
}

public async Task<InspectionResult> PassInspection(CancellationToken cancellationToken = default)
{
    if (await Stage(cancellationToken) != AwaitingInspection) return new InspectionResult(false, "NOT_AWAITING_INSPECTION");
    await reminders.CancelAsync(ActorType, Id, nameof(InspectionTimeout), cancellationToken);
    await Finish("RESTORED", cancellationToken);
    return new InspectionResult(true, null);
}

// Runs when the InspectionTimeout reminder fires.
public async Task InspectionTimeout(CancellationToken cancellationToken = default)
{
    if (await Stage(cancellationToken) != AwaitingInspection) return;
    await Finish("ESCALATED", cancellationToken);
}
```

And here is the workflow (`Engineering/HullRepairWorkflow.cs`, trimmed):

```csharp
context.SetCustomStatus("CURING");
await context.CallActivityAsync(nameof(DispatchDroneActivity), input);
await context.CallActivityAsync(nameof(ApplyPatchActivity), input);
await context.CreateTimer(TimeSpan.FromSeconds(10));

context.SetCustomStatus("AWAITING_INSPECTION");
string result;
try
{
    await context.WaitForExternalEventAsync<object>("InspectionPassed", InspectionWait);
    result = "RESTORED";
}
catch (TaskCanceledException)
{
    result = "ESCALATED";
}
await context.CallActivityAsync(nameof(RestoreSensorActivity), new RestoreInput(input.RepairId, input.SensorId, result));
```

The other languages have the same two shapes: the actor in `sensor-grid/actors.py`, `sensor-grid/actors.ts` or `HullRepairActor.java`, and the workflow in `engineering/workflow.py`, `engineering/workflow.ts` or `HullRepairWorkflow.java`. In Python, Java and TypeScript every reminder arrives in one method, `receive_reminder` or `receiveReminder`, which picks the step from the reminder's name. In .NET the reminder's name is the name of the method it calls.

Both versions work, and both survive a restart of the apps: reminders and durable timers both live in the Dapr Scheduler. The difference is who keeps track. In the actor, you do: the stages, the guards, two reminders and a cancel, spread over four methods, and the saved stage is the only answer to "what is it waiting for?". There is no history of the steps. In the workflow, Dapr keeps the position: the code reads in the order things happen, and the status and history show where it is.

The timeout path isn't part of the steps, because it takes five minutes. With the timeout, the actor's `InspectionTimeout` reminder and the workflow's timeout both end the repair as `ESCALATED`, and the restore step still runs. To try it, start the demo with a shorter timeout, `INSPECTION_TIMEOUT_SECONDS=20 dapr run -f .`, and don't pass the inspection.

**One-shot reminders.** Each reminder here fires once. On Dapr 1.19.2 a reminder with a period of zero fires non-stop in every SDK, so don't use that. Python, Java and TypeScript register the reminder with a due time and no period, and Dapr removes it after it fires. .NET (`Dapr.Actors.Next`) requires a period, so it registers a long period plus a TTL (time to live) just after the due time, which removes the reminder after its first firing.

**The opposite mistake.** An actor that keeps a `stage` and moves itself on with reminders is a workflow engine without history, retries or visibility. The opposite mistake is a workflow used as an entity: an eternal workflow (continue-as-new) that holds a sensor's state and takes "method calls" as external events. It works, but every call costs a history write, there is no read without a call, and it handles one event at a time. A sensor that exists and gets called over and over is an actor.

**Clean up.** Both workflow repairs have finished, so purge them:

```bash
dapr workflow purge repair-002 -a engineering
dapr workflow purge repair-003 -a engineering
```

If you leave a repair waiting for its inspection, terminate it first (`dapr workflow terminate <repairId> -a engineering`). Otherwise the next `engineering` app you start picks it up again.

### Demo 5: better together

The two tools in one design. `HullSensor` takes every reading and notices when one needs action. `HullRepairWorkflow` runs the repair. The sensor's own state makes sure one hot sensor gets one repair.

`HullSensor` gets a `mode` (`active` or `maintenance`, `active` by default) and a `repairs` count:

- **A hot reading starts a repair.** When a reading is over 80.0 and the sensor is `active`, `RecordReading` starts a repair with service invocation: it calls `engineering`'s `POST /repairs` through its own sidecar, with the repair ID `repair-<sensorId>-<repairs + 1>`. Then, in the same turn, it sets `mode` to `maintenance` and adds one to `repairs`.
- **A second hot reading starts nothing.** The sensor is in `maintenance`, so it records the reading and logs that a repair is already under way.
- **The workflow hands the sensor back.** `HullRepairWorkflow` is the one from Demo 4. Its `RestoreSensorActivity` now calls `CompleteRepair(result)` on the `HullSensor` actor in `sensor-grid`, which sets `mode` back to `active`. It runs after a timeout too, so a sensor never stays in `maintenance`.

The order and the ID are what make this safe:

- **The invocation comes before the state change.** If `engineering` can't be reached, the call fails, the turn fails and nothing is saved: the sensor stays `active`, and the next hot reading tries again. The other way round, a sensor could end up in `maintenance` with no repair behind it, and nothing would ever set it back.
- **The repair ID is deterministic.** If the turn fails after `engineering` started the workflow, the count wasn't saved, so the next hot reading asks for the same ID. `engineering` answers `409 {"error":"REPAIR_ALREADY_EXISTS"}` for a repair ID that is still running, and the actor counts that as started. No second repair.
- **One call at a time.** The actor handles one call at a time, so no second reading can arrive between the start of the repair and the switch to `maintenance`.

| App | Method and route | What it does |
|---|---|---|
| `sensor-grid` | `POST /sensors/{sensorId}/readings` | As in Demo 1, and the answer adds `mode` and `repairs`. When the reading started a repair, it also has `repairId`. |
| `sensor-grid` | `GET /sensors/{sensorId}` | `{"sensorId", "lastReading", "readings", "mode", "repairs"}`. |
| `engineering` | `POST /repairs`, `GET /repairs/{repairId}`, `POST /repairs/{repairId}/inspection` | As in Demo 4. A start for a repair ID that is still running answers `409 {"error":"REPAIR_ALREADY_EXISTS"}`. |

**Run it.** Do the clean start, run the demo, and send `node-a2` a normal reading. Nothing happens:

```bash
curl -s http://localhost:5601/sensors/node-a2
curl -s -X POST http://localhost:5601/sensors/node-a2/readings -H 'Content-Type: application/json' -d '{"hullTempC": 41.5}'
```

```json
{"sensorId":"node-a2","lastReading":null,"readings":0,"mode":"active","repairs":0}
{"sensorId":"node-a2","lastReading":41.5,"readings":1,"mode":"active","repairs":0}
```

Now a hot reading. The sensor starts a repair and goes into maintenance:

```bash
curl -s -X POST http://localhost:5601/sensors/node-a2/readings -H 'Content-Type: application/json' -d '{"hullTempC": 95.0}'
curl -s http://localhost:5301/repairs/repair-node-a2-1
```

```json
{"sensorId":"node-a2","lastReading":95,"readings":2,"mode":"maintenance","repairs":1,"repairId":"repair-node-a2-1"}
{"repairId":"repair-node-a2-1","status":"RUNNING","customStatus":"CURING","output":null}
```

Another hot reading, while the repair runs. It is recorded, and no second repair starts:

```bash
curl -s -X POST http://localhost:5601/sensors/node-a2/readings -H 'Content-Type: application/json' -d '{"hullTempC": 96.0}'
dapr workflow list -a engineering
```

```text
{"sensorId":"node-a2","lastReading":96,"readings":3,"mode":"maintenance","repairs":1}
NAME                ID                STATUS   CUSTOM STATUS  AGE
HullRepairWorkflow  repair-node-a2-1  RUNNING  "CURING"       1s
```

The answer has no `repairId`, and there is still one repair.

When the repair waits for its inspection (about 12 seconds after the hot reading), pass it, and read the repair and the sensor:

```bash
curl -s http://localhost:5301/repairs/repair-node-a2-1
curl -s -w ' %{http_code}\n' -X POST http://localhost:5301/repairs/repair-node-a2-1/inspection
curl -s http://localhost:5301/repairs/repair-node-a2-1
curl -s http://localhost:5601/sensors/node-a2
```

```text
{"repairId":"repair-node-a2-1","status":"RUNNING","customStatus":"AWAITING_INSPECTION","output":null}
{"repairId":"repair-node-a2-1"} 202
{"repairId":"repair-node-a2-1","status":"COMPLETED","customStatus":"AWAITING_INSPECTION","output":{"repairId":"repair-node-a2-1","sensorId":"node-a2","result":"RESTORED"}}
{"sensorId":"node-a2","lastReading":96,"readings":3,"mode":"active","repairs":1}
```

The sensor is `active` again, with `repairs: 1`.

The logs of both apps tell the story, `sensor-grid`:

```text
sensor-grid HullSensor node-a2 activated
sensor-grid HullSensor node-a2 reading 41.5, readings 1
sensor-grid HullSensor node-a2 reading 95.0 over limit, repair repair-node-a2-1 started
sensor-grid HullSensor node-a2 reading 96.0 over limit, repair already under way
sensor-grid HullSensor node-a2 repair finished with RESTORED, mode active
```

and `engineering`:

```text
engineering repair-node-a2-1 drone dispatched to node-a2
engineering repair-node-a2-1 patch applied
engineering repair-node-a2-1 sealant cured
engineering repair-node-a2-1 inspection passed
engineering repair-node-a2-1 node-a2 restored
```

The actor takes every reading cheaply and notices the one that needs action. The workflow runs the process of several steps, waits for a person and survives a restart. The actor's own state is the guard against a second repair, because it handles one call at a time. And the workflow reaches the actor from an activity, never from the workflow code, so a replay doesn't call it again.

**Clean up.**

```bash
dapr workflow purge repair-node-a2-1 -a engineering
```

### Which one to use

1. Does it have a start and an end? A **workflow**. Does it exist with an ID and get called over and over? An **actor**.
2. Must several steps all finish, even across crashes and deploys? A **workflow**.
3. Do many callers change the same thing at the same time? An **actor**.
4. Does it wait hours or days, for a timeout or for a person? A **workflow**. Recurring work for one entity, such as a heartbeat or a cleanup? An **actor reminder**.
5. Do you need to see where it is, pause it, terminate it or retry it? A **workflow**.
6. Many small, frequent, low-latency updates per entity? An **actor**.
7. A process that touches shared entities? **Both**: a workflow whose activities call actors.

## Where to go next

- **Dapr Workflow 101:** workflow patterns (chaining, fan-out/fan-in, monitor, human in the loop) and management, in [`workflow/`](../workflow/README.md).
- **Dapr Actors:** identity, turn-based concurrency, actors calling actors, and timers against reminders, in [`actors/`](../actors/README.md).
- **Retention policies:** remove the history of finished workflows automatically, instead of purging it by hand. [History retention policy](https://v1-19.docs.dapr.io/developing-applications/building-blocks/workflow/workflow-history-retention-policy/)
- **Multi-app workflows:** a workflow that runs its own activities, or child workflows, in other apps. That is a different feature from Demo 5, where `RestoreSensorActivity` runs in `engineering` and calls an actor in `sensor-grid`. [Multi application workflows](https://v1-19.docs.dapr.io/developing-applications/building-blocks/workflow/workflow-multi-app/)

## Smoke tests

`tests/workflows-actors` holds one script per demo. Each test runs the clean start (`tests/workflows-actors/purge.sh`), starts the demo, drives it with `curl`, checks the logs and the responses, terminates and purges the workflows it started, stops the demo and runs the clean start again, so Redis and the Scheduler are left clean. The clean-up only touches workflows whose IDs start with `diag-`, `rollout-`, `repair-` or `reading-`, because other tracks share the app ID `engineering`.

```bash
bash tests/workflows-actors/run-all.sh                     # every demo in every language, Java is slow
bash tests/workflows-actors/run-all.sh --demo 1 --lang python
bash tests/workflows-actors/smoke-demo1.sh python          # one demo, one language
```

The Demo 1 test checks that readings are stored per sensor, that bad readings and IDs answer 400, that the diagnostics workflow completes with the fixed output, that the sensor keeps its state after it is deactivated, that `engineering`'s metadata lists the internal workflow and activity actor types, and that both apps' keys are in Redis.

The Demo 2 test crashes the actor rollout after `node-a1` and checks that the firmware is 2.4, 2.3, 2.3 and stays that way for 15 seconds after the restart. It then crashes the workflow rollout at the same point and checks that it completes without a new request, with all three nodes at 2.4.

The Demo 3 test checks that both modes answer `readings: 100` with a `durationMs`, without comparing them, that the actor leaves at most 5 `sensor-grid` keys, that the workflows leave exactly 800 `engineering||*||reading-*` keys, and that the purge removes them.

The Demo 4 test runs both repairs through every stage, checks that an early inspection answers 409 on the actor and is kept by the workflow, and runs the timeout path once with `INSPECTION_TIMEOUT_SECONDS=5`, which ends both repairs as `ESCALATED`.

The Demo 5 test checks that a hot reading starts `repair-node-a2-1` and sets `maintenance`, that a second hot reading starts nothing, that the sensor is `active` with `repairs: 1` after the inspection, that a timed-out repair also hands the sensor back, and that a retried start of a running repair ID counts as started.
