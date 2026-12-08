# Durable agents demos

Demo apps for the Dapr University durable-agents track, in Python, in three agent
frameworks: **LangGraph**, **CrewAI** and **Strands**. The story: the starship ISV
Meridian reports a hull fault, and the ship's **damage-control officer** — an AI agent
with three tools — reads the sensor log, works out whether power has to be rerouted, and
files the repair order.

Two demos, the same agent in both:

- **Demo 1** runs the agent end to end and shows the three tool calls in order.
- **Demo 2** kills the app in the middle of the slow tool and starts it again. The run
  carries on where it stopped: the finished work is replayed from the workflow's history
  instead of being done twice, and only the tool that was in flight runs again.

The agent is durable because the runner turns the framework's own agent loop into a Dapr
Workflow, and every model turn and every tool call into a workflow activity. Diagrid
checkpoints after each one. That is the whole track: the framework writes the agent, the
workflow makes it survive a crash.

## These demos run against Diagrid, not a local Dapr

Every other track in this repo runs `dapr run -f .` against a local sidecar. **This one
does not.** The demos run against a Diagrid project with `diagrid dev run`, and there is
no local-Dapr fallback: no `dapr.yaml`, no `dapr init`, no Docker. The durable workflow
backend is the managed one that comes with the project, and the Console is where you look
at a run.

In Instruqt the sandbox already has the Diagrid CLI installed and a warmed `uv` cache,
and the lab's setup script puts your `OPENAI_API_KEY` in place and pre-builds the six demo
folders' dependencies. That is all it does. Logging the CLI in, creating the project and
creating the agent are still yours to do, on your own Diagrid account, and the lab's first
page walks you through them. Use this guide to run the demos on your own machine.

## Prerequisites

- Python 3.12 or 3.13 with [uv](https://docs.astral.sh/uv/). The apps' dependencies are
  installed by `uv` on the first run; nothing is installed globally.
- The [Diagrid CLI](https://docs.diagrid.io/catalyst/references/cli-reference/) (1.149.0
  or later) and a Diagrid account. Run `diagrid login` once.
- An OpenAI API key, exported as `OPENAI_API_KEY`. The agent calls `gpt-4.1-mini`.
- `curl`, to post a fault report.

No Dapr CLI and no Docker. The shell commands below assume a POSIX shell (Git Bash, WSL,
macOS or Linux). The track itself runs on a Linux sandbox.

```bash
export OPENAI_API_KEY=sk-...
```

An app started without it stops immediately with one line:

```text
OPENAI_API_KEY is not set. The damage-control agent calls OpenAI, so export OPENAI_API_KEY and start it again.
```

### Versions

Every version is pinned exactly in each app's `pyproject.toml` and `uv.lock`. The agent
loop — and with it the tool sequence this track measures — belongs to the version of the
framework it was measured on, so a `uv lock --upgrade` is a deliberate act, not
housekeeping.

| | Pin |
|---|---|
| `diagrid` (the runner) | 0.5.5, with the `[langgraph]`, `[crewai]` or `[strands]` extra |
| Dapr Python SDK | 1.19.0 |
| LangGraph | `langgraph` 1.2.25, `langchain-openai` 1.8.5 |
| CrewAI | `crewai` 1.15.49 |
| Strands | `strands-agents` 1.69.0 |
| Model | `gpt-4.1-mini` |

Demo 2 pins `fastapi`, `uvicorn` and `pydantic` on top of that, because it builds its own
FastAPI app instead of letting `runner.serve()` build one — that is where the two `/crash`
routes come from.

## Set up the project and the agent

One project holds the whole track. Create it, and make it the one the CLI uses:

```bash
diagrid project create meridian-repair --wait --use
```

Then register the agent. `damage-control` is the app ID the demos connect as, and the app
cannot connect until the agent exists:

```bash
diagrid agent create damage-control --wait
```

Nothing else has to be provisioned. The managed workflow backend comes with the project,
and `diagrid dev run` creates the components it needs on the first run.

## Ports

The agent listens on **5601**. There is no Dapr HTTP port: the sidecar is Diagrid's, not a
local one, so there is nothing on localhost to call but the app itself. Run one demo at a
time — every demo in every framework uses the same port and the same app ID.

| App | App port | Dapr HTTP port |
|---|---|---|
| `damage-control` | 5601 | none (runs against Diagrid) |

## The demos

| Demo | Folder | Run file | What it shows |
|---|---|---|---|
| 1. Damage control | `<framework>/demo1-damage-control` | `dev-damage-control.yaml` | The agent answers a fault report with three tools, in order. One workflow, one activity per step. |
| 2. Crash recovery | `<framework>/demo2-crash-recovery` | `dev-crash-recovery.yaml` | The same agent, killed four seconds into the ten-second tool. The restarted app finishes the run it did not start. |

`<framework>` is `langgraph`, `crewai` or `strands`. The two demos are one layer deep in
each framework's folder, where the other tracks in this repo have a language there
instead. The app itself is in `damage-control/` inside the demo folder: `app.py` (the
agent, the framework wiring and the HTTP surface) and `tools.py` (three plain Python
functions, identical in all three frameworks).

The three frameworks are the same demo three times. The tools, the fault report, the
repair order, the HTTP surface and the port are identical, and the system prompt is the
same words in all three — CrewAI is the one that splits them, across its agent's role,
goal and backstory, because that is how CrewAI builds a system prompt. Everything else
that differs is `app.py`'s framework wiring.

## Switching frameworks

All three frameworks' demos register the same agent, `damage-control`, on purpose: the
commands, the port, the run files and the project are then the same whichever one you
pick. What is not the same is what each framework records under that agent — its runs
carry the framework in their workflow name (`dapr.langgraph.DamageControl.workflow`,
`dapr.crewai.…`, `dapr.strands.…`). **Before you move to another framework, delete the
agent and create it again, so the next one starts from a clean registration:**

```bash
diagrid agent delete damage-control --wait --yes
diagrid agent create damage-control --wait
```

**Deleting the agent takes its workflow runs with it.** The Console has nothing left to
show for the framework you were on, so look at a run *before* you switch, not after.
Straight after the delete, and before the re-create:

```bash
$ diagrid workflow list --id damage-control
No workflow executions found in project "meridian-repair" that match the selection filters
```

That is an ordinary empty result, not an error — the command still exits 0.

Between demo 1 and demo 2 of the *same* framework there is nothing to delete.

## Demo 1: the damage-control officer

Pick a framework and start the demo from its demo folder:

```bash
cd durable-agents/langgraph/demo1-damage-control   # or crewai/, or strands/
diagrid dev run -f dev-damage-control.yaml --approve
```

That is the whole command. The run file starts the app with `["uv", "run", "python",
"app.py"]` from `damage-control/`, which is where the `pyproject.toml` is, so `uv`
installs the app's dependencies into the app's own virtualenv on the first run. Don't put
another `uv run` in front of `diagrid dev run`: the CLI is not one of the app's
dependencies and the outer `uv run` does nothing.

The first start of a framework is slow — a cold `uv sync` of an agent framework takes a
minute or two. **Wait for this line before you post anything:**

```text
== APP - damage-control == READY: damage-control accepts runs
```

Not `Uvicorn running`, which comes earlier and means less: the port is open before
`diagrid dev run` has finished wiring the app connection, and a run posted into that gap
comes back `HTTP 500 failed to create workflow instance: context canceled`. The app prints
`READY:` once a run really will be accepted. (If a run is refused for half a minute the
app says so in a `STILL WAITING:` line that names the usual causes, and keeps trying.)

In a second terminal, report the fault:

```bash
curl -s -X POST localhost:5601/agent/run -H 'Content-Type: application/json' \
  -d '{"task": "Hull plating alarm on deck 7"}'
```

The call blocks for 15 to 20 seconds — it returns when the run is finished — and the
`diagrid dev run` terminal shows the whole story:

```text
🔁 Workflow dapr.langgraph.DamageControl.workflow run graph-6c190342-281c6199 started on damage-control: https://catalyst.diagrid.io/workflows/damage-control/graph-6c190342-281c6199?project=meridian-repair
== APP - damage-control == TOOL 1 read_sensor_log fault_id=deck7-plating
== APP - damage-control == TOOL 2 check_power_routing fault_id=deck7-plating (10s)
== APP - damage-control == TOOL 3 order_repair fault_id=deck7-plating order_id=RO-6812
== APP - damage-control == INFO:     127.0.0.1:60176 - "POST /agent/run HTTP/1.1" 200 OK
```

Three tools, once each, in the order the prompt asks for. The instance ID in the `🔁` line
is a link straight into the Console.

LangGraph interleaves two more lines of its own between those, one pair per graph node.
CrewAI and Strands print no lines of their own between the `TOOL` lines:

```text
== APP - damage-control ==   [WORKFLOW] Step 3, pending_nodes=['tools']
== APP - damage-control ==   [ACTIVITY] Executing node 'tools' as Dapr activity
```

**What you won't see is Diagrid's probe.** It asks the app connection for `GET /` every
few seconds, and uvicorn logs a line for every request it serves, so left alone a run of
this length carries three of them — the runs behind this guide put at least one between
`TOOL 2` and `TOOL 3` in all three frameworks. Every `app.py` in this track adds a filter
to uvicorn's access logger (`QuietRootProbe`, at the bottom of the file) that drops the
line for `GET /` and nothing else: your own `POST` is still logged, and so is a 404 on a
path you got wrong. The probe itself still gets a `404`, which is the right answer to a
route no demo serves, and lab 4 of the Instruqt track uses it as its "is the app up?"
check.

The answer is JSON, and **its shape is the framework's, not the track's.** All three carry
`instance_id`, `workflow_id` and `type` (`workflow_completed`; a run that failed also
answers HTTP 200, with `workflow_failed`), and then:

| Framework | Instance ID | The agent's answer is in | Also carries |
|---|---|---|---|
| LangGraph | `graph-…` | `output.messages[-1].content` | `steps` (a count of graph steps, 7 on a clean run), `status` |
| CrewAI | `crewai-…` | `final_response`, a plain string | `iterations` (model turns, 4 on a clean run), `status` |
| Strands | `strands-…` | `result`, a plain string | `tool_calls`, one entry per tool call with its arguments |

```json
{"instance_id":"crewai-b5d0b23c-eb78a6b5","type":"workflow_completed","workflow_id":"crewai-b5d0b23c-eb78a6b5","final_response":"The recent sensor readings for deck 7's hull plating indicate a hull stress of 0.42 kPa above nominal at frame 12 ... A repair order has been successfully filed, with the ID RO-6812.","iterations":4,"status":"completed"}
```

The prose changes from run to run; the repair order does not. `deck7-plating` always files
**`RO-6812`**, because `order_id_for` derives the ID from the fault with a SHA-256 digest
instead of generating one. That is not decoration — it is the point of the track. A Dapr
activity runs *at least* once, so a tool that was in flight when the process died runs
again when the workflow resumes. An ID that was generated would give the ship two repair
orders for one crack in the hull.

| fault ID | repair order |
|---|---|
| `deck7-plating` | `RO-6812` |
| `deck3-coolant` | `RO-0984` |
| `deck9-sensor-array` | `RO-1736` |

Ask for the run's status with the instance ID from the answer:

```bash
curl -s localhost:5601/agent/run/<instance_id>
```

```json
{"workflow_id":"graph-6c190342-281c6199","status":"WorkflowStatus.COMPLETED","custom_status":null,"created_at":"2026-12-04 16:23:33.249172","last_updated_at":"2026-12-04 16:23:48.587433"}
```

`status` is the stringified Dapr enum, so it reads `WorkflowStatus.COMPLETED` rather than
`COMPLETED`.

Stop the demo with Ctrl+C in the `diagrid dev run` terminal.

### Three things to try

- **Another fault.** `'{"task": "Coolant pressure dropping on deck 3"}'` picks
  `deck3-coolant` and files `RO-0984`. The sensor log has three faults and the prompt
  lists their IDs, so the agent chooses rather than guesses.
- **A fault that is not on file**, for example `'{"task": "Cargo bay door fault on deck
  5"}'`. The agent does not invent a fault ID. What it did on the run this README was
  checked against is work through all three faults on file instead, one tool call per
  turn, and file all three repair orders — a 19-step run with three ten-second routing
  checks in it, so give it a minute. (If an unknown ID ever does reach `read_sensor_log`,
  the tool answers with the known IDs rather than raising: a tool that raises ends the
  run, a tool that explains itself lets the agent recover.)
- **The ten seconds.** `check_power_routing` sleeps on purpose. It is the window demo 2
  kills the app in.

## Demo 2: the crash

Same agent, different routes. Demo 2 serves exactly two, and they are not demo 1's:
`POST /crash/run` and `POST /crash/kill`. **`POST /agent/run` and `GET /agent/run/{id}` are
not on this demo** — those two come from `runner.serve()`, and demo 2 is the one demo in the
track that does not call it: serve() builds a FastAPI app of its own, with no room on it
for the `/crash` routes, so this demo builds its app by hand instead. So `POST /crash/run`
is how you start a run here, there is no `GET` to poll one with, and the Console is where
you watch a run.
(Posting the same `id` again is how you collect the answer afterwards; that is further
down.)

`POST /crash/run` takes the workflow instance ID, so you choose the name you will look up
in the Console, and `kill_after_seconds` arms the crash *inside* the slow tool so it lands
at a known point instead of wherever your reflexes put it.

```bash
cd durable-agents/langgraph/demo2-crash-recovery   # or crewai/, or strands/
diagrid dev run -f dev-crash-recovery.yaml --approve
```

Wait for `READY: damage-control accepts runs` again, then start a run that will die.
`kill_after_seconds` is counted from the moment `check_power_routing` starts, and that tool
runs for ten seconds, so the working range is **1 to 9**: the crash has to land while the
tool is still running or there is nothing in flight to resume. Ask for 10 or more and
`arm_self_kill` clamps the value to 9 and says so in the log, rather than letting the crash
land after the tool has returned and the whole lesson read false.

```bash
curl -s -X POST localhost:5601/crash/run -H 'Content-Type: application/json' \
  -d '{"id": "fault-4471", "prompt": "Hull plating alarm on deck 7", "kill_after_seconds": 4}'
```

Four seconds into `check_power_routing`, the app kills itself. `curl` prints nothing and
exits non-zero (56, "connection reset") — the connection died with the process, which is
what a crash looks like from outside. The first terminal stops here:

```text
🔁 Workflow dapr.langgraph.DamageControl.workflow run fault-4471 started on damage-control: https://catalyst.diagrid.io/workflows/damage-control/fault-4471?project=meridian-repair
== APP - damage-control == TOOL 1 read_sensor_log fault_id=deck7-plating
== APP - damage-control == TOOL 2 check_power_routing fault_id=deck7-plating (10s) -- this process kills itself 4s from here, as kill_after_seconds asked
== APP - damage-control == CRASH killing this process 4s into check_power_routing, as asked by kill_after_seconds
❌ App process "damage-control" exited with exit code: 1
ℹ️  App already stopped: damage-control
✅ Disconnected App ID "damage-control"
ℹ️  Shutting down...
Dev session failed: App process "damage-control" exited with exit code: 1
```

The dev session ends with the app, so there is nothing left to Ctrl+C. TOOL 1 finished.
TOOL 2 announced itself and never returned. TOOL 3 never ran. The workflow, though, is not
in the app — it is in the project, waiting for a worker. Look for yourself while the app
is down:

```bash
diagrid workflow list --id damage-control
```

```text
APP ID            WORKFLOW ID    NAME                                     START AT                          END AT    STATUS
damage-control    fault-4471     dapr.langgraph.DamageControl.workflow    2026-12-04T16:26:30.519714236Z              running
```

Start the app again, same command, same run file:

```bash
diagrid dev run -f dev-crash-recovery.yaml --approve
```

Post nothing. The scheduler hands the unfinished run to the new worker as soon as it
connects, which can be *before* the app's `READY:` line — the resumed activity does not
wait for the readiness probe, which is only there for runs you start yourself. The
terminal you never touched shows:

```text
== APP - damage-control == TOOL 2 check_power_routing fault_id=deck7-plating (10s) -- kill the app now (POST /crash/kill) to watch the run resume
== APP - damage-control == READY: damage-control accepts runs
== APP - damage-control == TOOL 3 order_repair fault_id=deck7-plating order_id=RO-6812
```

The second TOOL 2 line reads differently from the first because nothing is armed this
time: the tool tells you how to crash the app yourself, which is the next section.

**That is the lesson, and it is arithmetic.** Count the `TOOL` lines across both
terminals:

| Tool | Times it ran | Why |
|---|---|---|
| `TOOL 1 read_sensor_log` | **once in total** | It had finished. Its result was replayed from the workflow's history, not re-run. |
| `TOOL 2 check_power_routing` | **twice in total** | It was in flight when the process died, so the activity ran again. An activity runs *at least* once. |
| `TOOL 3 order_repair` | **once in total** | It had not started yet, and it ran for the first time after the restart. |

Nothing was lost and nothing finished was repeated — and the one thing that *was* repeated
is harmless, because `order_id_for` is deterministic.

The crash killed the request that was waiting for the answer, so ask for it again. Same
ID, no `kill_after_seconds` this time:

```bash
curl -s -X POST localhost:5601/crash/run -H 'Content-Type: application/json' \
  -d '{"id": "fault-4471", "prompt": "Hull plating alarm on deck 7"}'
```

This call does not start a second run. It finds the instance already there, attaches to it
and hands back the answer that run recorded, saying exactly that:

```json
{"id":"fault-4471","result":{...},"message":"run fault-4471 already exists and is WorkflowStatus.COMPLETED; this is the answer it recorded, not a new run"}
```

`result` is the agent's answer in the framework's own shape, the same one demo 1's table
describes. The assessment carries `RO-6812`, the same repair order the uncrashed run would
have filed.

### Crashing it yourself

`kill_after_seconds` is a convenience, not the lesson. Leave it out of the body — or send
`0` or a negative, which this demo reads as the same thing, nothing armed — and the run
waits for you: `TOOL 2` prints `-- kill the app now (POST /crash/kill) to watch the
run resume`, and you have its ten seconds to do exactly that, from a second terminal:

```bash
curl -s -X POST localhost:5601/crash/kill
```

The app logs one line and goes, and `curl` reports the reset connection again:

```text
== APP - damage-control == CRASH /crash/kill killing this process to simulate a worker crash
❌ App process "damage-control" exited with exit code: 1
```

From there it is demo 2 again: start the app, and the run resumes on its own.

`POST /crash/kill` is demo scaffolding: an unauthenticated endpoint that terminates the
process. It is there to make a crash reproducible on command. Don't copy it into anything
real.

**Don't reach for Ctrl+C instead.** Ctrl+C asks for an orderly shutdown, and an orderly
shutdown is the one thing this demo is not about: uvicorn's handler lets the in-flight
request finish first, and the in-flight request here is the `/crash/run` that is waiting
on the whole run — so the likely outcome is the run completing normally, not a worker
dying mid-activity. The demo's own kill path exists for exactly this reason: `tools.py`
uses `os._exit` rather than `sys.exit`, because unwinding through uvicorn would be "a
controlled exit wearing a crash's name". Use `/crash/kill` or `kill_after_seconds` to
crash it, and keep Ctrl+C for stopping a demo you are finished with.

## The WARNING the Strands demos print

Both Strands demos log one line, once per process, prefixed like every other app line:

```text
== APP - damage-control == No state store configured for runner 'damage-control': conversation history is kept in this process only and will not survive a restart or be shared between replicas. Add a Dapr state component named 'agent-memory' (or pass state_store) for durable history.
```

**Where it appears is worth a moment, because it is demo 2's lesson showing up in the
logging.** The line is printed the first time the process touches the history store, and
the two ends of the conversation are two different activities:

- **A fresh run** starts with `strands_load_history`, so the line lands right after
  `READY:`, before `TOOL 1`.
- **The restarted process in demo 2** never runs `strands_load_history` — that activity
  completed before the crash and is replayed from the workflow's history instead of being
  executed again, exactly as `TOOL 1` is. So nothing warns while the run resumes. The
  first history call this process makes is `strands_save_history`, at the end of the run,
  and the line appears **after `TOOL 3`** instead.

If you only ever read the fresh-run case you would conclude the warning marks the start of
a run. It marks the first history access, and on a resumed run that is the save at the
end.

It is the SDK's own line, it is true, and on the face of it it is the exact opposite of
what demo 2 goes on to prove. It is not. Read it carefully: it is about **conversation
history between runs** — what the agent remembers of an *earlier* run that shared its
`session_id`. That is not configured here, so it lives in the process and dies with it.

**One run's own progress is a different thing and lives in the workflow**, which is
durable whether or not a state store exists. That is why demo 2 can kill the process in
the middle of a run and still finish that run.

The demos leave the warning alone on purpose. Silencing a true warning in teaching
material is worse than explaining it, and the only way to make it go away is to add a
state component — a second kind of persistence to explain, which would not change what
either demo shows. LangGraph and CrewAI do not print this line; only Strands keeps
conversation history this way.

## What the Console shows

Every run is a workflow. The `🔁 Workflow …` line in the `diagrid dev run` terminal links
straight to it, or open the project at
[catalyst.diagrid.io](https://catalyst.diagrid.io/) and find the run under the
`damage-control` agent. The step graph is the agent loop, one node per checkpoint, with
the ten-second tool visible in the timings.

**The three frameworks do not produce the same graph, and no single description covers
all three.** Every figure below was read off a completed run's execution graph in the
Console, not from the source:

| | LangGraph | CrewAI | Strands |
|---|---|---|---|
| workflow name | `dapr.langgraph.DamageControl.workflow` | `dapr.crewai.DamageControl.workflow` | `dapr.strands.DamageControl.workflow` |
| nodes in a clean three-tool run | **13** | **9** | **11** |
| a model turn | one `officer` step | one `call_llm_activity` step | one `strands_call_model` step |
| a tool call | part of one `tools` step | one `execute_tool_activity` step | one `strands_execute_tool` step |
| per-edge step | one `evaluate_condition_activity` per conditional edge | none | none |
| around the loop | nothing | nothing | `strands_load_history` first, `strands_save_history` last |
| where the step names come from | **this demo's own graph node names** | the framework, fixed | the framework, fixed |

The same three runs, as node sequences:

```text
LangGraph  start → officer → evaluate_condition_activity → tools  (×3, one per tool)
                 → officer → evaluate_condition_activity → end
CrewAI     start → call_llm_activity → execute_tool_activity      (×3)
                 → call_llm_activity → end
Strands    start → strands_load_history
                 → strands_call_model → strands_execute_tool      (×3)
                 → strands_call_model → strands_save_history → end
```

LangGraph's step names are the odd ones out and the row above is not a quibble. The runner
registers one activity *per graph node, named after the node*, so `officer` and `tools` are
names this demo's author chose — a LangGraph agent whose nodes were called something else
would show something else. CrewAI's and Strands' names are their runners' and are the same
in any app.

Strands' two extra steps are the conversation history from the WARNING section above:
`strands_load_history` and `strands_save_history` are the agent's memory *across* runs that
share a `session_id`, not the run's own progress.

## How reliably does the agent follow the three steps?

Demo 1's whole shape is "three tools, once each, in order", and demo 2's arithmetic rests
on it, so it was measured rather than hoped for. `tests/durable-agents/stability-demo1.sh`
posts the same fault report twenty times against one running app and counts the clean
runs. The demo-2 row is a second measurement and a different one: five runs of
`tests/durable-agents/smoke-demo2.sh <framework>` per framework, each in its own throwaway
project and each killing the app four seconds into the slow tool, counting the `TOOL` lines
across the two run logs the crash leaves behind.

> **These figures were measured on `gpt-4o-mini`, and the track now runs `gpt-4.1-mini`.**
> The model was changed on 2026-12-07 because the OpenAI project behind CI has no access to
> `gpt-4o-mini` (`403 model_not_found`). How reliably an agent follows three steps is a
> property of the model as much as of the framework, so treat the rows below as the shape
> that was true of the old model and expect to re-measure. The scripts that produced them
> are unchanged and still in `tests/durable-agents/`.

| | LangGraph | CrewAI | Strands |
|---|---|---|---|
| demo 1: three tools, once each, in order — twenty runs | 20/20 | 20/20 | 20/20 |
| demo 2: TOOL 1 once, TOOL 2 twice, TOOL 3 once — five crash-and-resume runs | 5/5 | 5/5 | 5/5 |
| `temperature=0` reaches the model | yes | **no** | yes |

**The three numbers are not like-for-like.** `temperature=0` is declared in all three
apps, and in LangGraph and Strands it reaches OpenAI. In CrewAI it does not:
diagrid 0.5.5's `call_llm_activity` rebuilds the call out of the model name, the messages
and the tool definitions and drops everything else, so those twenty runs are at OpenAI's
default temperature. CrewAI's 20/20 is the harder-won number of the three, not an equal
one.

### A model turn that asks for two tools at once

The prompt tells the agent to call one tool at a time and wait for its answer, and that is
what it does — but a model is free to ask for two tools in one turn, and this is where the
frameworks stop being interchangeable:

- **LangGraph:** both tools run inside one `tools` node, which is **one workflow
  activity**. A crash inside the second takes the first down with it, so after the restart
  the resumed run re-runs TOOL 1 and demo 2's "TOOL 1 ran once" arithmetic does not hold.
- **CrewAI and Strands:** each tool call is its own activity, always, however the model
  batches them. The arithmetic survives a batched turn.

Measured over twenty runs: LangGraph batched 0 times, CrewAI 1 time, Strands could not be
measured (its response body records every tool call but never which turn asked for it). So
a batched turn is rare and the demo is reliable — but if you ever see demo 2 resume and
re-run TOOL 1, this is why, and LangGraph is the framework where it can happen. The
behaviour is written down here rather than drilled out of the prompt, because it belongs
to the framework and is worth recognising when you meet it in your own agent.

## Clean up

Delete the project when you are done. It takes the agent, the components and every
workflow run with it:

```bash
diagrid project delete meridian-repair --wait --yes
diagrid project use <your-usual-project>
```

`--use` on the create made `meridian-repair` your default project, and deleting a project
does not hand the default back — the CLI says so itself and leaves you with no default at
all:

```text
Set the default project using:
diagrid project list
diagrid project use <project>
```

## Smoke tests

The track's smoke tests live in `tests/durable-agents/`. They create their own throwaway
project, run each demo end to end against it and delete the project again:

```bash
bash tests/durable-agents/run-all.sh                     # all three frameworks, both demos
bash tests/durable-agents/run-all.sh --framework crewai
```

They need the same `OPENAI_API_KEY` and Diagrid login as the demos.
`tests/durable-agents/README.md` describes the harness, the readiness line and the
stability probe.
