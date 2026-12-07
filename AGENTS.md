# AGENTS.md

Guidance for coding agents working in this repository.

## What this repo is

This repo holds the sample code for the Dapr University tracks that run on Instruqt. It contains only the demo apps, their Dapr resources, READMEs and smoke tests. The Instruqt assignments, challenge text and sandbox setup scripts live in another repo. Don't add them here.

Learners read this code, so clarity matters more than cleverness. Every demo must be easy to follow, must run with one command, and must behave the same in every language it ships in.

## Layout

| Folder | What it holds |
|---|---|
| `dapr-101/` | The introductory track: service invocation and pub/sub per language, plus a sidecar-only state management lab |
| `secrets/`, `pubsub/`, `bindings/` | Building-block deep-dive tracks, each in .NET, Python and Java |
| `workflow/` | The Dapr Workflow 101 track, in .NET, Python, Java and TypeScript |
| `actors/` | The Dapr Actors track, in .NET, Python, Java and TypeScript |
| `workflows-actors/` | The Dapr Workflows and Actors track: five demos, each running a `sensor-grid` actors app and an `engineering` workflows app, in .NET, Python, Java and TypeScript |
| `workflow-aspire/` | Empty workspace for the Aspire track. Learners create `MeridianDiagnostics` here, so no code is committed |
| `agents/` | The Dapr Agents track (Python only): demos adapted from `dapr/dapr-agents` v1.1.1 quickstarts, shared components in `agents/python/resources/` |
| `deepagents/`, `langgraph/`, `MAF/` | AI agent tracks: one app per framework, made durable with Dapr Workflow |
| `durable-agents/` | The Durable Agents track (Python only): the same damage-control agent in three agent frameworks (`langgraph/`, `crewai/`, `strands/`), two demos each. **Runs against Diagrid, not a local Dapr** |
| `tests/<track>/` | Smoke tests for the building-block tracks (`run-all.sh`, `smoke-demoN.sh`, `lib.sh`, and a script that starts the track's container) |
| `docs/superpowers/` | Design specs, implementation plans and research notes per track |
| `data/` | Pre-baked GitHub issue and PR snapshots used by the agent tracks |

**`durable-agents/` breaks two of this repo's habits, on purpose.** Its second level is an agent *framework* (`langgraph/`, `crewai/`, `strands/`) where every other track has a language, because the track's whole subject is what the framework does to the agent loop; and it is the only track with no local-Dapr path at all — no `dapr.yaml`, no `dapr run -f .`, no `dapr init`. It runs against a Diagrid project with `diagrid dev run -f <file> --approve` and nothing else. Don't add a local-Dapr fallback to it, and don't copy its layout into a building-block track.

**`pubsub/` and `bindings/` are the reference tracks.** They are the most recent and most consistent. When you add a track or a demo, copy their structure, naming and idioms. For TypeScript, `workflow/` is the reference: it is the only track with a TypeScript version. Don't copy the older tracks: `secrets/` still targets Dapr 1.18. Don't upgrade an older track unless you're asked to.

## Structure of a building-block track

```text
<track>/
  README.md                    # prerequisites, ports, how to run each demo, what to look at
  sql/ or other shared files   # only when the track needs them (bindings/sql/init.sql)
  dotnet/
    resources/                 # components shared by every .NET demo of this track
    Demo1-CronTrigger/
      dapr.yaml                # multi-app run file
      resources/               # components and subscriptions for this demo only
      Engineering/             # one folder per app
  python/
    resources/
    demo1-cron-trigger/
      dapr.yaml
      resources/
      engineering/
  java/
    resources/
    demo1-cron-trigger/
      dapr.yaml
      resources/
      engineering/
```

- **Folder names follow each language's conventions.** .NET uses PascalCase (`Demo1-CronTrigger/Engineering`). Python, Java and TypeScript use kebab-case (`demo1-cron-trigger/engineering`), and their app folder names are the app IDs.
- **The languages match.** The same demo in each language has the same app IDs, app ports, Dapr HTTP ports, component names, endpoints, JSON contract (keys, key order, error bodies) and log lines. The README is written once for all of the track's languages, and the smoke tests assert on these values.
- **Ports.** Each track has its own range, and one demo runs at a time. Pub/sub apps use 5101–5103 with Dapr HTTP ports 3510–3512. Bindings apps use 5201–5202 with 3520–3521. Workflow apps use 5301 with 3530 (and Dapr gRPC port 50330, which the workflow SDKs use). Actors apps use 5401 with 3540, Dapr gRPC 50340, and .NET's actor channel on 5402. Agents apps use 5501–5502 with 3550–3552. Workflows and actors apps use 5601 (and 5602 in .NET) with 3560 and Dapr gRPC 50360 for `sensor-grid`, and share `engineering` 5301/3530/50330 with `workflow/`. Durable Agents apps also use 5601, with **no Dapr HTTP port**: that track runs against Diagrid, so there is no local sidecar to call. **`durable-agents/` and `workflows-actors/` therefore overlap on 5601** — the two tracks were built in parallel and each took what was then the next free block. One demo runs at a time, so nothing breaks in practice, but don't run them together, and renumber one of them before a third track claims 5601 too. A new track takes the next block (57xx and 357x).
- **Components.** Components shared by every demo in a language go in `<lang>/resources/`. A demo's own components and subscriptions go in `<demo>/resources/`. Apps only use a component's name, such as `pubsub` or `ship-db`, and never the technology behind it. That keeps the swap-the-provider demos honest.
- **A theme.** Each track tells a small story with fictional names, for example orders in pub/sub and a starship's engineering deck in bindings. Keep the names fictional. Don't use trademarked characters or ships.
- **Order of work.** A new track starts with a spec in `docs/superpowers/specs/` and a plan in `docs/superpowers/plans/`. The README and smoke tests are part of the track, not extras.

## Multi-app run files (`dapr.yaml`)

Every demo has a `dapr.yaml` in its demo folder, and runs with `dapr run -f .` from that folder.

```yaml
version: 1
common:
  resourcesPaths:
    - ../resources   # shared by this language's demos
    - ./resources    # this demo's own
apps:
  - appID: engineering
    appDirPath: ./engineering
    appPort: 5201
    daprHTTPPort: 3520
    command: ["uv", "run", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "5201"]
```

- **Don't set `appLogDestination` or `daprdLogDestination`.** By default the app and sidecar logs are written to `<appDirPath>/.dapr/logs`, and the app log is also printed to the console. The Dapr Dev Dashboard and the smoke tests both read those log files. `.dapr/` is git-ignored per track.
- Set `daprHTTPPort` explicitly, because the README's `curl` commands and the smoke tests use it.
- An app that only calls its sidecar, such as a streaming subscriber or a one-shot agent, has no `appPort`.
- The command per language: .NET `["dotnet", "run", "--urls", "http://localhost:<port>"]`, Python `["uv", "run", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "<port>"]` (or `["uv", "run", "python", "<script>.py"]` for a script), Java `["mvn", "-q", "spring-boot:run"]` with `server.port` set in `application.properties`, TypeScript `["npm", "start"]` with `"start": "tsx app.ts"` in `package.json`.
- `MAF/PrDigest` is a .NET Aspire app, and its AppHost starts the sidecars, so it has no `dapr.yaml`. `langgraph/supply_chain_auditor/supply-chain-auditor-langgraph.yaml` is a Diagrid Catalyst file for `diagrid dev run`. The local Dapr run file next to it is `dapr.yaml`. Every demo in `durable-agents/` has a Diagrid run file (`dev-damage-control.yaml`, `dev-crash-recovery.yaml`) and no `dapr.yaml` at all: it sets `appLogDestination: console`, no `daprHTTPPort`, and its command is `["uv", "run", "python", "app.py"]` because the app's `pyproject.toml` is in the app folder, not the demo folder.

## Versions

- **Dapr:** CLI and runtime 1.19.1. The workflow track uses runtime 1.19.2 (CLI stays 1.19.1) because its Instruqt track does, and the actors track uses the same versions as workflow.
- **.NET:** SDK 10, with `net10.0` minimal APIs. Packages `Dapr.Client` / `Dapr.AspNetCore` / `Dapr.Messaging` / `Dapr.Workflow` 1.19.1.
- **Python:** 3.12+ with [uv]. Each app has its own `pyproject.toml` and `uv.lock`. Pin the Dapr SDK exactly: `dapr==1.19.0`.
- **Java:** 17 with Maven and Spring Boot 4.0.8. Use the `spring-boot-starter-webmvc` starter, plus `spring-boot-starter-restclient` when the app uses a `RestClient`. Jackson 3 (`tools.jackson.*`), `io.dapr:dapr-sdk` 1.19.0 (`io.dapr:dapr-sdk-workflows` 1.19.0 for workflows), and the package `io.diagrid.university.<track>.<app>`. Exception: the Java actors demos and the `workflows-actors` `sensor-grid` apps use `io.dapr.spring:dapr-spring-boot-starter` 1.19.1 instead of `dapr-sdk`, because its actor beans (`ActorRuntime`, `ActorClient`) need it.
- **TypeScript:** Node.js 24 with npm. `@dapr/dapr` 3.19.0, Express 5.3.0, and `tsx` 4.23.15 to run the `.ts` files without a build step. `typescript`, `@types/node` and `@types/express` are dev dependencies, for type checking with `npx tsc`. Pin every version exactly in `package.json` and commit `package-lock.json`.
- **Other packages:** pin exact versions, such as `cloudevents==2.2.0` and `CloudNative.CloudEvents` 2.9.0.

[uv]: https://docs.astral.sh/uv/

## Idiomatic code per language

Write each language the way a developer of that language would, not as a translation of another language. The behaviour must match across languages; the shape of the code doesn't have to. Use the current SDK APIs: the obsolete and deprecated invoke APIs were replaced on purpose (see `bindings/` Demo 4).

- **Keep app folders flat.** Put an app's code files directly in its app folder, the same as `workflow/` and `bindings/`. Don't add subfolders or subpackages for code; the only exception is the Java Maven layout under `src/main/java/<package>`. Split code by file, not by folder. Name files, types and methods the way each language does: .NET PascalCase, one type per file; Python snake_case modules; Java one type per file in one package; TypeScript camelCase methods in a few modules such as `app.ts` and `actors.ts`. A learner moving between tracks then finds files in the same places.

### .NET

- Use minimal APIs in `Program.cs`, with the domain types in their own files (`ShipDb.cs`, `WarpCoreReading.cs`).
- Register one `DaprClient` as a singleton: `builder.Services.AddSingleton(new DaprClientBuilder().Build())`. Register helpers such as `ShipDb` with DI, and inject them into the handlers.
- Return `TypedResults` (`TypedResults.Ok(...)`, `TypedResults.Json(..., statusCode: 500)`) from typed handler lambdas.
- Do startup work in an `IHostedService`.
- Log with `ILogger<T>` and message templates.
- Use records for contracts, and `System.Text.Json` with camelCase.
- Call other apps through `DaprClient.CreateInvokeHttpClient("<app-id>")`.
- For workflows, `builder.Services.AddDaprWorkflow()` adds the runtime and a `DaprWorkflowClient`. The 1.19 SDK's source generator registers every `Workflow` and `WorkflowActivity` class under its class name, so don't register them again in the options: that logs an "already registered" warning.

### Python (`pubsub/python` and `bindings/python` are the examples)

- Use FastAPI under uvicorn, with async endpoints.
- Use the async Dapr client, `dapr.aio.clients.DaprClient`. Open it once in a `lifespan` context manager with `async with DaprClient() as client:`, and do startup work there, before `yield`, so no request can race it. Store it on `app.state`.
- Hand the client and helpers to endpoints through `Depends`, with `Annotated` aliases such as `ShipDbDep = Annotated[ShipDb, Depends(get_ship_db)]`. Don't use globals.
- Use Pydantic models for contracts, with snake_case fields and camelCase JSON (`ConfigDict(alias_generator=to_camel, validate_by_name=True)`). Set `response_model=` on endpoints. A `TypedDict` is fine for a plain JSON body you match with `match`.
- **Errors:** register one `@app.exception_handler(grpc.RpcError)` that turns any failed Dapr call into the track's error body, so endpoints only describe the happy path.
  - Catch `grpc.RpcError`, not `DaprGrpcError`. The async client's `invoke_binding` raises a raw `grpc.aio.AioRpcError`.
  - `save_state` can also raise `DaprInternalError`.
  - In `workflow/`, domain errors such as a missing jump (404) are raised as a small exception (`JumpError`), with its own `@app.exception_handler`, not returned from the endpoint.
- Log with `logging.getLogger("<app-id>")` and `%`-style arguments.
- Use type hints everywhere and `collections.abc` types.

### Java (`pubsub/java` and `bindings/java` are the examples)

- Use Spring Boot with `@RestController` classes, constructor injection, and package-private classes where possible.
- Declare one `DaprClient` `@Bean` in the `*Application` class. It is `AutoCloseable`, so Spring closes it.
- Declare the workflow runtime as a `WorkflowRuntime` `@Bean` too (it is `AutoCloseable`, so Spring closes it) and start it from an `ApplicationListener<ApplicationReadyEvent>` bean.
- Use records for request and response bodies. Their component order is the JSON key order.
- Controllers return concrete types such as `List<ReadingRow>` or `void` for a cron trigger. They don't return `ResponseEntity` and don't use try/catch for API errors.
- Map exceptions to responses in one `@RestControllerAdvice` class (`ApiErrors`): use `@ExceptionHandler` with `@ResponseStatus` for `DaprException` and the domain exceptions.
- Block on the SDK's Mono with `.block()` inside controllers. This keeps the servlet stack simple to read.
- For startup work, use an `@EventListener(ApplicationReadyEvent.class)` (except the workflow runtime, see above) that waits for the sidecar first with `daprClient.waitForSidecar(...)`.
- Inject configuration such as the Dapr HTTP port with `@Value("${DAPR_HTTP_PORT:3520}")`.
- Log with SLF4J.

### TypeScript (`workflow/typescript` is the example)

- Use ESM (`"type": "module"` in `package.json`) and strict TypeScript. `tsconfig.json` sets `strict`, `noEmit` and `allowImportingTsExtensions`, so imports name the real file (`./workflow.ts`).
- Run the app with `tsx`, so there is no build step for the learner. `npx tsc` only type-checks.
- Use Express 5 with `async` route handlers. Express 5 passes an error thrown in an async handler to the error middleware.
- Create one `DaprWorkflowClient` and one `WorkflowRuntime` at module level in `app.ts`, and `await workflowRuntime.start()` before `app.listen(...)`.
- Write a workflow as an `async function*` generator that yields the SDK's tasks (`yield ctx.callActivity(...)`), and activities as plain `async` functions, in `workflow.ts`.
- Register workflows with `registerWorkflowByName` and activities with `registerActivityWithName`, and call activities by that name string. `ctx.callActivity(fn)` uses the function's JavaScript name, not the registered one.
- Use plain `interface`s for contracts, with camelCase fields, so the JSON needs no mapping.
- Map failed Dapr calls to the error body in one Express error-handling middleware (`(err, req, res, next) => ...`), so route handlers only describe the happy path.
- Log with `console.log` and `console.warn`, using the exact log lines. In workflow code, guard log lines with `if (!ctx.isReplaying())`.
- The 3.19.0 SDK logs each workflow step at info level and ignores the `logger` option for those lines, so expect that noise in the app log.

### All languages

- **No Dapr code where Dapr doesn't need it.** An input binding target or a declarative subscriber is a plain HTTP endpoint, and a CloudEvent is read with the open CloudEvents SDK. Point this out in a comment, because it is part of the lesson.
- **Comments explain the Dapr concept on the line where it happens:** what the sidecar does, why the status code matters, what the component name stands for. Write for a learner. Don't narrate obvious code.
- **Fail visibly:**
  - Return the agreed error body, such as `{"error": "BINDING_FAILED"}` or `{"error": "INVALID_ORDER"}`, with a fitting status.
  - Log the warning line the README documents.
  - Choose status codes on purpose. Dapr retries on non-2xx, so a cron tick or an unreadable message answers 200 or `DROP` when a retry can't help.
- **Validate input the same way everywhere** (same rules, same limits). Exception: the workflow track deliberately keeps validation minimal (defaults for missing fields only). Use parameter placeholders such as `$1` in SQL, never string concatenation.
- **Stateful demos start clean.** An app that writes to a store clears its own data on startup, so earlier runs, or other languages, don't leak in.
  - Exception: workflow demos don't purge on startup, because that would break Demo 1's restart lesson. The README's clean-up step and the smoke tests' EXIT trap handle leftover workflows.
  - Exception: actors demos don't clear on startup either, because Dapr has no API to wipe actor state, and Demo 4's restart lesson needs the state and the reminder to survive. The track's clean start is `tests/actors/purge.sh`, run with the demo stopped; the README and the smoke tests use it.
  - Exception: workflows and actors demos don't clear on startup, for both reasons above: the `sensor-grid` actor state can't be wiped through Dapr, and Demo 2's crash lesson needs the workflows and the actor state to survive a restart. The track's clean start is `tests/workflows-actors/purge.sh` (the `sensor-grid` keys and the `HullRepair` reminders), run with the demo stopped. The README's clean-up steps and the smoke tests' EXIT trap purge the track's workflows.

## Verifying changes

- Start the track's backing service if it has one: `bash tests/bindings/start-postgres.sh` or `bash tests/pubsub/start-rabbitmq.sh`.
- Run the smoke tests:
  - All demos: `bash tests/<track>/run-all.sh`
  - One demo or language: `bash tests/<track>/run-all.sh --demo 2 --lang python`
- Run the tests for every language you touched. A change to a shared contract (ports, log lines, JSON, error bodies) touches all three.
- The smoke tests start each demo with `dapr run -f`, so they also exercise the run file.
- Failure paths aren't covered by the smoke tests. Check them by hand, for example by stopping the backing container, and note the result in the PR.
- The agent tracks have their own READMEs, `RUNBOOK.md` and tests, and need an OpenAI key.
- `tests/durable-agents/` is the one exception to "the smoke tests start each demo with `dapr run -f`": it starts each demo with `diagrid dev run`, and every run creates a throwaway Diagrid project and deletes it again, so it needs an OpenAI key **and** a Diagrid login (`diagrid login`, or `DIAGRID_API_KEY`). Without either, a smoke script prints `SKIP: <reason>` and exits **75**; `run-all.sh` turns that 75 into a `SKIP` row carrying the reason and **exits 0**, because its exit status is non-zero only when something FAILed. So read the summary, not the exit code, to tell a skipped leg from a passing one — `rc == 75` never reaches a caller of `run-all.sh`.

## Conventions for docs and commits

- **Each track README** covers prerequisites, a port table, a demo table, then one section per demo with the exact `curl` commands, expected output and log lines.
- **Commit messages:** Conventional Commits scoped to the track, such as `feat(bindings): ...`, `fix(pubsub): ...` or `docs(bindings): ...`.
- **Secrets:** never commit them. Templates are `*.example.json`, and the real files are git-ignored. The local connection strings in demo components are marked as local-only in a comment.
