# Dapr Actors demos

Demo apps for the Dapr University Actors track, in .NET, Python, Java and TypeScript. The story: the ship's **operations** console on the *ISV Meridian* runs the cargo holds, a quartermaster who moves crates between them, and life support on the decks. Each of those is a Dapr actor. The demos show five ideas:

- **Identity:** each actor ID is its own object with its own state. `hold-a` and `hold-b` are two actors of the type `CargoHold`.
- **Lifecycle:** Dapr activates an actor on its first call and deactivates it when it has been idle for a while. Its state stays in the state store.
- **Turn-based concurrency:** Dapr runs one call at a time per actor. A hundred calls at once to the same hold still land one after the other.
- **Actors call actors:** the quartermaster calls the holds through a proxy, and each call is a turn on the hold it calls.
- **Timers vs reminders:** a reminder survives a restart of the app, because the Dapr Scheduler holds it. A timer doesn't.

An actor is a class in your app. The Dapr sidecar decides where each actor runs, sends it its calls one at a time, and saves its state in the actor state store. Your app never creates an actor with `new`: it asks for a proxy with an actor type and an ID, and calls methods on that proxy.

In Instruqt the sandbox setup script prepares everything below for you. Use this guide to run the demos on your own machine.

## Prerequisites

- [Dapr CLI](https://docs.dapr.io/getting-started/install-dapr-cli/) 1.19.1 and Dapr runtime 1.19.2, installed with `dapr init --runtime-version 1.19.2` (Docker required). The demos keep actor state in the Redis container that `dapr init` starts, and the reminders in Demo 4 live in the Scheduler container it starts.
- For the [smoke tests](#smoke-tests) only: `lsof`, which the scripts use to stop the demo apps, `python3`, which they use to read the JSON answers, and the `docker` CLI, which the clean start uses to delete the actor state from the Redis container
- The runtime for the language you want to run:
  - .NET SDK 10
  - Python 3.12 or later with [uv](https://docs.astral.sh/uv/)
  - Java 17 with Maven (the Java demos use Spring Boot 4.0.8)
  - Node.js 24. Run `npm ci` once in each TypeScript demo's `operations` folder before the first `dapr run`. It installs the exact versions in the committed `package-lock.json`.

The shell commands below assume a POSIX shell (Git Bash, WSL, macOS or Linux). The track itself runs on a Linux sandbox.

## Ports

Every demo uses the same app ID and ports in every language, so run one demo at a time:

| App | App port | Dapr HTTP port | Dapr gRPC port |
|---|---|---|---|
| `operations` | 5401 | 3540 | 50340 |
| `operations` (.NET only, actor channel) | 5402 | | |

You call the endpoints on 5401 in every language. In Python, Java and TypeScript the sidecar also calls the actors on 5401: the SDK adds its own routes to the same web server. .NET is the exception. The .NET SDK (`Dapr.Actors.Next`) gets its actor calls over a gRPC stream that the app opens to the sidecar, and the sidecar needs an HTTP/2 channel to the app for that. So the .NET apps listen on a second port, 5402, and their `dapr.yaml` sets `appPort: 5402` and `appProtocol: grpc`. Both ports are set in `Operations/appsettings.json`. Everything you do with `curl` stays on 5401.

The actor SDKs talk to the sidecar over gRPC, which is why each `dapr.yaml` also sets the gRPC port.

## Clean start

Every demo, in every language, uses the app ID `operations`. Actor state and reminders are stored per app ID, so a hold loaded in one run, or in another language, would still be there in the next run. Dapr has no API that wipes a store, so the apps can't clean up after themselves. Before you start a demo, clear what earlier runs left:

1. Stop the demo that is running, with Ctrl+C.
2. Wait for the shell prompt to return. The sidecar and the app take a few seconds to stop, and a demo started too early fails because its ports are still in use.
3. Run these two commands:

   ```bash
   # Run with the demo stopped: a running actor keeps its state in memory and writes it back.
   docker exec dapr_redis sh -c "redis-cli --scan --pattern 'operations||*' | xargs -r redis-cli DEL"
   dapr scheduler delete-all actor/LifeSupport
   ```

The first command deletes the `operations` app's keys, and only those, so other tracks' data in the same Redis is safe. The second deletes the Demo 4 reminders from the Scheduler. `bash tests/actors/purge.sh` runs the same two commands, and refuses to run while the demo is still up.

Demo 4 has one step where you restart the app **without** the clean start. That is on purpose, and the step says so.

## The demos

| Challenge | .NET folder | Python, Java and TypeScript folder | What it shows |
|---|---|---|---|
| 1 | `Demo1-CargoHolds` | `demo1-cargo-holds` | Each hold ID is its own actor with its own state. Holds are activated on their first call, deactivated when idle, and keep their state in Redis. |
| 2 | `Demo2-LoadingFrenzy` | `demo2-loading-frenzy` | 100 concurrent loads into one hold: all 100 land through the actor, and almost all get lost without it. |
| 3 | `Demo3-Quartermaster` | `demo3-quartermaster` | An actor that calls other actors: the quartermaster moves crates between holds. |
| 4 | `Demo4-LifeSupport` | `demo4-life-support` | A timer and a reminder on one actor. After a restart only the reminder fires again. |

Folder names follow each language's conventions: .NET uses PascalCase (`Demo1-CargoHolds/Operations`), Python, Java and TypeScript use kebab-case (`demo1-cargo-holds/operations`).

Every demo runs the same way. Do the [clean start](#clean-start), then pick the folder for your language and the demo you want, for example Demo 1:

```bash
cd actors/dotnet/Demo1-CargoHolds   # Python: actors/python/demo1-cargo-holds, Java: actors/java/demo1-cargo-holds, TypeScript: actors/typescript/demo1-cargo-holds
dapr run -f .
```

Stop it with Ctrl+C, which stops both the app and its sidecar. Run the `curl` commands in a second terminal. The first run of a Java demo is slow while Maven downloads dependencies.

The sidecar needs the Redis container to start. If Redis isn't running, the sidecar exits with `Failed to init component statestore` in its log. Start it with `docker start dapr_redis` and run the demo again.

### Errors and logs

All demos check their input the same way before they call an actor:

- A hold or deck ID is lowercase letters, digits and dashes, at most 32 characters. Anything else answers `400 {"error":"INVALID_ID"}`.
- A `count` is a JSON integer from 1 to 1000. A missing count, a string such as `"5"` or a number such as `2.5` answers `400 {"error":"INVALID_COUNT"}`.

When a call to an actor fails (the sidecar is down, or the actor threw), the endpoint answers `500 {"error":"ACTOR_CALL_FAILED"}` and the app logs a warning that starts with `operations actor call failed:`.

The apps log the same lines in every language. Each language adds its own prefix (`INFO:operations:` in Python, a timestamp and logger name in Java, `info: <class>` on the line above in .NET). The expected output below shows the lines without those extras.

### Demo 1: cargo holds

`CargoHold` is the actor type. Each hold ID, such as `hold-a`, is one actor of that type with one piece of state: `crates`, the number of crates in the hold. The demo has two endpoints:

| Method and route | What it does |
|---|---|
| `POST /holds/{holdId}/crates` | Calls `AddCrates` on that hold. Body: `{"count": 5}`. Answers `200 {"holdId": "hold-a", "crates": 5}` with the new total. |
| `GET /holds/{holdId}` | Calls `GetCrates`. Answers `200 {"holdId": "hold-a", "crates": 5}`. A hold that was never loaded answers `crates: 0`. |

You won't find `new CargoHold` anywhere in the code. The endpoint asks the SDK for a proxy with the actor type `CargoHold` and the ID `hold-a`, and calls `AddCrates` on that proxy. The proxy sends the call to the sidecar, and Dapr finds the actor, activating it first if needed. Dapr decides where the actor runs, not your code.

Run the demo, then load `hold-a` twice and `hold-b` once in a second terminal:

```bash
curl -s -X POST http://localhost:5401/holds/hold-a/crates -H 'Content-Type: application/json' -d '{"count": 5}'
curl -s -X POST http://localhost:5401/holds/hold-a/crates -H 'Content-Type: application/json' -d '{"count": 3}'
curl -s -X POST http://localhost:5401/holds/hold-b/crates -H 'Content-Type: application/json' -d '{"count": 2}'
```

```json
{"holdId":"hold-a","crates":5}
{"holdId":"hold-a","crates":8}
{"holdId":"hold-b","crates":2}
```

`operations` logs:

```text
operations CargoHold hold-a activated
operations CargoHold hold-a loaded 5 crates, now 5
operations CargoHold hold-a loaded 3 crates, now 8
operations CargoHold hold-b activated
operations CargoHold hold-b loaded 2 crates, now 2
```

Read both holds:

```bash
curl -s http://localhost:5401/holds/hold-a
curl -s http://localhost:5401/holds/hold-b
```

```json
{"holdId":"hold-a","crates":8}
{"holdId":"hold-b","crates":2}
```

The two holds have separate state. The code is the same class, but each ID is its own actor. Each hold was activated once, on its first call.

**Deactivation.** Now wait. About 15 seconds after its last call, each hold is deactivated:

```text
operations CargoHold hold-a deactivated
operations CargoHold hold-b deactivated
```

The 15 seconds is the idle timeout, set in each app's actor runtime config (`ActorIdleTimeout` in .NET, `actor_idle_timeout` in Python, `setActorIdleTimeout` in Java, `actorIdleTimeout` in TypeScript). Deactivation drops the actor from the app's memory. Read `hold-a` again:

```bash
curl -s http://localhost:5401/holds/hold-a
```

```json
{"holdId":"hold-a","crates":8}
```

The log shows `operations CargoHold hold-a activated` a second time, and the 8 crates are still there. The state was never in memory only: the sidecar saved it in Redis at the end of each call.

**The actor state store.** Open `resources/statestore.yaml` in the language folder (for example `actors/dotnet/resources/statestore.yaml`). It is the Redis component that `dapr init` creates, plus one line:

```yaml
  - name: actorStateStore
    value: "true"
```

That line makes this store the actor state store. The app never names it: the sidecar saves every actor's state there. Only one store per app can have the flag, because the sidecar must know where to find an actor's state without being told by the actor. The store also needs transactions, because the sidecar writes all the state changes of one call in one transaction, and ETags, which Dapr uses to make sure a write isn't based on stale data. Redis supports both.

**The keys.** While the demo runs, list the keys the actors wrote:

```bash
docker exec dapr_redis redis-cli --scan --pattern 'operations||*'
```

Python, Java and TypeScript:

```text
operations||CargoHold||hold-a||crates
operations||CargoHold||hold-b||crates
```

.NET:

```text
operations||actors-next:CargoHold:hold-a:crates
operations||actors-next:CargoHold:hold-b:crates
```

Every key starts with the app ID, then the actor type, the actor ID and the state name. Python, Java and TypeScript go through the sidecar's actor state API, which builds the key with `||` between the parts. The .NET SDK, `Dapr.Actors.Next`, saves actor state through the regular State API with its own key format, `actors-next:<type>:<id>:<name>`, and the sidecar adds the app ID in front. It also wraps the value in an envelope that records how it was serialized. Read a value to see the difference:

```bash
docker exec dapr_redis redis-cli HGETALL 'operations||CargoHold||hold-a||crates'             # Python, Java, TypeScript
docker exec dapr_redis redis-cli HGETALL 'operations||actors-next:CargoHold:hold-a:crates'   # .NET
```

Python, Java and TypeScript:

```text
data
8
version
2
```

.NET:

```text
data
{"header":{"magic":209,"formatVersion":1,"formKind":2,"serializerId":"dapr-json","serializerVersion":1},"value":8}
version
2
```

`version` is the ETag: it went up by one with each of the two loads. In both formats, actor state is ordinary keys in your state store.

### Demo 2: loading frenzy

This demo shows turn-based concurrency. It adds one endpoint with two modes:

| Method and route | What it does |
|---|---|
| `POST /holds/{holdId}/frenzy?mode=actor` | Empties the hold, then makes 100 concurrent `AddCrates(1)` calls through the actor proxy. Answers `{"mode": "actor", "expected": 100, "actual": …, "durationMs": …}`, where `actual` is the hold's crate count afterwards. |
| `POST /holds/{holdId}/frenzy?mode=direct` | The same 100 loads without an actor. It saves `0` under the key `frenzy-{holdId}` through the State API, then runs 100 concurrent tasks that each read the key, wait 20 ms, and save the value plus one. |

A missing or unknown `mode` answers `400 {"error":"INVALID_MODE"}`. `durationMs` is the time the 100 calls took, without the reset and the final read. The 20 ms wait in the direct mode stands in for the real work a handler does between its read and its write, such as a price lookup or a validation call.

Both modes run the same read-modify-write: read the count, add one, write it back. Here is what to expect before you run them:

- **`actor` mode: `actual` is always 100.**
- **`direct` mode: `actual` is 1, now and then 2.** All 100 tasks read 0 before any task wrote, so every task wrote 0 + 1.

Run the demo, then start both frenzies in a second terminal:

```bash
curl -s -X POST 'http://localhost:5401/holds/hold-a/frenzy?mode=actor'
curl -s -X POST 'http://localhost:5401/holds/hold-a/frenzy?mode=direct'
```

```json
{"mode":"actor","expected":100,"actual":100,"durationMs":93}
{"mode":"direct","expected":100,"actual":1,"durationMs":53}
```

`operations` logs one line per frenzy. The first call to `hold-a` also activates it, and about 15 seconds after the last frenzy the idle hold is deactivated:

```text
operations CargoHold hold-a activated
operations frenzy hold-a mode=actor expected=100 actual=100 durationMs=93
operations frenzy hold-a mode=direct expected=100 actual=1 durationMs=53
operations CargoHold hold-a deactivated
```

Your `durationMs` values will differ. If you run each mode a few times, `actor` stays at 100 and `direct` stays at 1 or 2. There is no `loaded N crates` line in this demo, because 100 of them would bury the frenzy line.

Why the actor gets all 100: the proxy sends each call to the sidecar, and the sidecar queues the calls for `hold-a` and gives the actor one at a time. Each `AddCrates` is a turn, and no other call to `hold-a` can run between its read and its write. `AddCrates` has no lock and no retry, because the turn already keeps other calls out.

**The cost.** `durationMs` is higher in `actor` mode, because the 100 calls wait in line. One very busy actor ID is a bottleneck: it can never do two things at once, however many app instances you run. So don't use actors when one piece of data gets so many calls that they must run in parallel, or when the data isn't naturally split into many small, independent units such as holds, carts or devices. Actors fit when there are many IDs, each with a modest load.

**Without actors.** The direct mode loses updates because nothing stops two writers from overwriting each other. The usual fixes, without actors, are an ETag (the State API's first-write-wins option: a write based on a stale read is refused, and the caller retries) or a distributed lock around the read and the write. Both work, but you write that code yourself and have to get it right. An actor gives you the same guarantee per ID without it.

### Demo 3: quartermaster

The quartermaster is an actor that calls other actors. There is one quartermaster on the ship, the actor `Quartermaster` with the ID `meridian`. The demo keeps the Demo 1 endpoints, so you can load holds, and adds two:

| Method and route | What it does |
|---|---|
| `POST /transfers` | Calls `Transfer` on the quartermaster. Body: `{"from": "hold-a", "to": "hold-b", "count": 10}`. Answers `200` with the transfer count and both holds. Too few crates in `from` answers `409 {"error":"INSUFFICIENT_CRATES"}`. The same hold for `from` and `to` answers `400 {"error":"SAME_HOLD"}`, without calling an actor. |
| `GET /quartermaster` | Calls `GetTransfers`. Answers `200 {"transfers": 1}`, the number of transfers that succeeded. |

`Transfer` calls `RemoveCrates` on the `from` hold and then `AddCrates` on the `to` hold, through proxies, the same way the endpoints call actors. Each of those calls is a turn on that hold. If `RemoveCrates` answers that the hold has too few crates, the quartermaster stops there, doesn't count the transfer, and returns the refusal. The refusal is a return value (`ok: false` with a reason), not an exception, because an exception loses its type on the way back through the sidecar.

Run the demo, then load `hold-a` and move 10 crates:

```bash
curl -s -X POST http://localhost:5401/holds/hold-a/crates -H 'Content-Type: application/json' -d '{"count": 10}'
curl -s -X POST http://localhost:5401/transfers -H 'Content-Type: application/json' -d '{"from": "hold-a", "to": "hold-b", "count": 10}'
```

```json
{"holdId":"hold-a","crates":10}
{"transfers":1,"from":{"holdId":"hold-a","crates":0},"to":{"holdId":"hold-b","crates":10}}
```

`operations` logs the activation of each hold on its first call (`hold-a` when you load it, `hold-b` when the quartermaster adds to it), then the transfer:

```text
operations CargoHold hold-a activated
operations CargoHold hold-b activated
operations Quartermaster meridian moved 10 crates from hold-a to hold-b
```

Read both holds and the quartermaster:

```bash
curl -s http://localhost:5401/holds/hold-a
curl -s http://localhost:5401/holds/hold-b
curl -s http://localhost:5401/quartermaster
```

```json
{"holdId":"hold-a","crates":0}
{"holdId":"hold-b","crates":10}
{"transfers":1}
```

**A transfer that's too big.** `hold-a` is empty now:

```bash
curl -s -X POST http://localhost:5401/transfers -H 'Content-Type: application/json' -d '{"from": "hold-a", "to": "hold-b", "count": 10}'
```

```json
{"error":"INSUFFICIENT_CRATES"}
```

The status is `409`, and `operations` logs `operations Quartermaster meridian refused 10 crates from hold-a: INSUFFICIENT_CRATES`. Nothing moved, and `GET /quartermaster` still answers `{"transfers":1}`.

**Ten transfers at once.** Load `hold-a` with 10 crates, fire ten 1-crate transfers at the same time, and read the holds:

```bash
curl -s -X POST http://localhost:5401/holds/hold-a/crates -H 'Content-Type: application/json' -d '{"count": 10}'
for i in 1 2 3 4 5 6 7 8 9 10; do
  curl -s -o /dev/null -X POST http://localhost:5401/transfers -H 'Content-Type: application/json' -d '{"from": "hold-a", "to": "hold-b", "count": 1}' &
done; wait
curl -s http://localhost:5401/holds/hold-a
curl -s http://localhost:5401/holds/hold-b
curl -s http://localhost:5401/quartermaster
```

```json
{"holdId":"hold-a","crates":10}
{"holdId":"hold-a","crates":0}
{"holdId":"hold-b","crates":20}
{"transfers":11}
```

The total is still 20 crates: no crate was lost or counted twice. The quartermaster takes one transfer at a time, and so does each hold.

Two things actors don't give you:

- **No transactions across actors.** Each actor is consistent with itself, not with other actors. If `AddCrates` on `hold-b` failed after `RemoveCrates` on `hold-a` succeeded, the 10 crates would be gone: nothing rolls back the remove. A process that needs to undo earlier steps when a later one fails (compensation) belongs in Dapr Workflow, not in a chain of actor calls.
- **No calling back.** The quartermaster calls the holds, and a hold never calls the quartermaster. While the quartermaster waits for a hold, its own turn is still running. A call from the hold back into the quartermaster would wait for that turn to end, and the turn waits for the hold: a deadlock. Reentrancy (see [Where to go next](#where-to-go-next)) allows such a call back, and these demos don't use it.

### Demo 4: life support

`LifeSupport` keeps the air breathable on one deck. Each deck ID is an actor, and it does two kinds of scheduled work:

- **`AirCheck`, a timer:** due after 5 seconds, then every 5 seconds. A timer belongs to the active actor in the app's memory. It is gone when the actor is deactivated or the app stops.
- **`ScrubberCycle`, a reminder:** due after 10 seconds, then every 10 seconds. A reminder is a job in the Dapr Scheduler, the same service the Jobs API and Dapr Workflow use. It outlives the app: after a restart the Scheduler fires it again, and Dapr activates the actor to receive it.

Both counters, `airChecks` and `scrubberCycles`, are actor state, so they survive a restart. The demo has three endpoints:

| Method and route | What it does |
|---|---|
| `POST /life-support/{deckId}/start` | Calls `Start`, which registers the timer and the reminder. Answers `202`. Calling it again replaces both, it doesn't add a second timer or reminder. |
| `POST /life-support/{deckId}/stop` | Calls `Stop`, which unregisters both. Answers `204`. |
| `GET /life-support/{deckId}` | Answers `200 {"deckId": "deck-7", "airChecks": 4, "scrubberCycles": 2}`. |

The timer and reminder names are `AirCheck` and `ScrubberCycle` in every language, because you see them in the sidecar's output below. The methods they call follow each language's naming (`AirCheck` in .NET, `air_check` in Python, `airCheck` in Java and TypeScript). In Python, Java and TypeScript every reminder arrives in one method, `receive_reminder` or `receiveReminder`. In Python and Java that method gets the reminder's name; in TypeScript it gets only the reminder's payload. In .NET the reminder name is the name of the method it calls.

**1. Start deck 7.** Run the demo, then:

```bash
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://localhost:5401/life-support/deck-7/start
```

```text
202
```

`operations` logs an air check every 5 seconds and a scrubber cycle every 10:

```text
operations LifeSupport deck-7 air check 1 (timer)
operations LifeSupport deck-7 air check 2 (timer)
operations LifeSupport deck-7 scrubber cycle 1 (reminder)
operations LifeSupport deck-7 air check 3 (timer)
operations LifeSupport deck-7 air check 4 (timer)
operations LifeSupport deck-7 scrubber cycle 2 (reminder)
```

After about 20 seconds, read the status:

```bash
curl -s http://localhost:5401/life-support/deck-7
```

```json
{"deckId":"deck-7","airChecks":4,"scrubberCycles":2}
```

Your counts will be higher if you take longer than 20 seconds, and that is fine for every status read in this demo: what matters is that `airChecks` stops counting after the restart in step 3 and `scrubberCycles` keeps going.

The deck has had no call from you since `start`, yet it isn't deactivated after 15 seconds: each timer firing counts as activity.

**2. Look at what is registered.** The sidecar lists an actor's timers and reminders (new in Dapr 1.19):

```bash
curl -s http://localhost:3540/v1.0/actors/LifeSupport/deck-7/timers
curl -s http://localhost:3540/v1.0/actors/LifeSupport/deck-7/reminders
```

```json
{"timers":[{"name":"AirCheck","actorType":"LifeSupport","actorID":"deck-7","dueTime":"5000ms","period":"@every 5s","callback":"AirCheck"}]}
{"reminders":[{"name":"ScrubberCycle","actorID":"deck-7","actorType":"LifeSupport","dueTime":"10000ms","period":"@every 10s"}]}
```

That is the .NET output. Both answers are objects with a list inside (`{"timers":[...]}` and `{"reminders":[...]}`), not bare lists. The fields depend a little on the SDK: Python, for example, writes `dueTime` as `0h0m5s0ms0μs`, adds a `data` field and names its own callback, `air_check`. The reminder also shows up in the Scheduler, as a job named after the actor type, the ID and the reminder:

```bash
dapr scheduler list | grep LifeSupport
```

```text
actor/LifeSupport/deck-7/ScrubberCycle   -11.38s   2   -1.38s
```

The columns are the job name, when it began, how often it has fired and when it last fired. Without the `grep` you also see jobs from other apps that use the same Scheduler.

The timer isn't there: the Scheduler only holds reminders.

**3. Restart the app.** Stop the demo with Ctrl+C, wait for the shell prompt, and start it again with `dapr run -f .`. **Don't run the clean start in between**: this step is about what survives.

Don't send any request. Within a few seconds of the app being ready, the reminder fires into the new process and activates the deck, and the scrubber cycles carry on counting. No air check is logged:

```text
operations LifeSupport deck-7 scrubber cycle 3 (reminder)
operations LifeSupport deck-7 scrubber cycle 4 (reminder)
```

Read the status and the sidecar's lists again:

```bash
curl -s http://localhost:5401/life-support/deck-7
curl -s http://localhost:3540/v1.0/actors/LifeSupport/deck-7/timers
curl -s http://localhost:3540/v1.0/actors/LifeSupport/deck-7/reminders
```

```json
{"deckId":"deck-7","airChecks":4,"scrubberCycles":4}
{"timers":[]}
{"reminders":[{"name":"ScrubberCycle","actorID":"deck-7","actorType":"LifeSupport","dueTime":"10000ms","period":"@every 10s"}]}
```

`scrubberCycles` kept counting, and `airChecks` stayed where it was before the restart. `/timers` is empty and `/reminders` still lists `ScrubberCycle`. The timer lived in the old process and nothing brought it back. The reminder lived in the Scheduler.

**4. Stop deck 7.**

```bash
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://localhost:5401/life-support/deck-7/stop
curl -s http://localhost:3540/v1.0/actors/LifeSupport/deck-7/reminders
```

```text
204
{"reminders":[]}
```

Both are unregistered, and nothing fires any more. `dapr scheduler list` no longer shows `actor/LifeSupport/deck-7/ScrubberCycle`.

Use a timer for work that only matters while the actor is active, such as a periodic check of something it holds in memory. Use a reminder for work that must happen even if the app restarts, such as a deadline or a recurring job. A reminder that you don't stop keeps firing, across restarts, until you unregister it: that is why the [clean start](#clean-start) deletes the `LifeSupport` reminders.

## Where to go next

These actor features aren't in the demos, because the four SDKs don't support them the same way. Each links to the Dapr 1.19 docs:

- **Reentrancy:** lets an actor call back into an actor that is waiting on it, within the same call chain, without a deadlock. [Actor reentrancy](https://v1-19.docs.dapr.io/developing-applications/building-blocks/actors/actor-reentrancy/)
- **State TTL:** makes an actor's state expire after a number of seconds. [Actors API: TTL](https://v1-19.docs.dapr.io/reference/api/actors_api/#ttl)
- **Reminder failure policies:** how often, and how quickly, Dapr retries a reminder whose callback fails. [Timers and reminders: error handling](https://v1-19.docs.dapr.io/developing-applications/building-blocks/actors/actors-timers-reminders/#error-handling)
- **Per-type config:** a different idle timeout or drain setting for each actor type, with `entitiesConfig`. [Actor runtime configuration](https://v1-19.docs.dapr.io/developing-applications/building-blocks/actors/actors-runtime-config/)
- **.NET pub/sub actors and state machines:** in `Dapr.Actors.Next`, an actor can receive messages from a pub/sub subscription stream, and a state machine actor can declare its states and transitions. [Subscription streams](https://v1-19.docs.dapr.io/developing-applications/sdks/dotnet/dotnet-actors-next/dotnet-actorsnext-streams/) and [state machine actors](https://v1-19.docs.dapr.io/developing-applications/sdks/dotnet/dotnet-actors-next/dotnet-actorsnext-statemachine/)

## Smoke tests

`tests/actors` holds one script per demo. Each test runs the clean start (`tests/actors/purge.sh`), starts the demo, drives it with `curl`, checks the logs and the responses, stops the demo and runs the clean start again, so Redis and the Scheduler are left clean.

```bash
bash tests/actors/run-all.sh                     # every demo in every language, Java is slow
bash tests/actors/run-all.sh --demo 1 --lang python
```

The Demo 1 test checks that a fresh hold reads `crates: 0`, that two holds keep separate counts, that bad counts and IDs answer 400, that a hold is deactivated after it has been idle and is activated again with its state, and that the actor state is in Redis.

The Demo 2 test runs the actor frenzy three times and checks that `actual` is 100 every time, runs the direct frenzy three times and checks that `actual` stays below 100, and checks that both return a `durationMs` and that a missing or unknown mode answers 400.

The Demo 3 test checks that a transfer moves crates, that a transfer that's too big answers 409 and changes nothing, that ten concurrent transfers keep the total and are all counted, and that `SAME_HOLD`, bad counts and bad IDs answer 400.

The Demo 4 test checks that both log lines appear after `start` and that the sidecar lists the timer and the reminder, that calling `start` twice doesn't double the timer, that after a restart without the clean start only the reminder fires and `/timers` is empty, and that nothing fires in the 15 seconds after `stop`.
