# Durable agents smoke tests

Smoke tests for the durable-agents track demos, one run per framework (`crewai`,
`langgraph`, `strands`). The demo app listens on port 5601 and one demo runs at a time.

## What they need

- An `OPENAI_API_KEY` environment variable.
- A Diagrid login (`diagrid login`) or a `DIAGRID_API_KEY` environment variable. When the
  key is set it is used to log in first; otherwise your existing login is used as it is.

When either is missing, the scripts print `SKIP: <what is missing>` and exit 75, so
`run-all.sh` reports a SKIP and passes on a fork's pull request.

## What they do to your Diagrid org

Every run creates a throwaway project (`ci-durable-agents-local-<pid>`, or the name in
`CI_PROJECT_NAME`), makes it the current project, and deletes it again when the run ends,
also on failure, Ctrl+C or SIGTERM. The project that was current before the run is selected
again. Only the project the run created is deleted, never one matched by pattern. If
`CI_PROJECT_NAME` names a project that already exists, the run refuses it and deletes nothing.
If the org is at its project cap, the run fails with a message that names the cap as a
possible cause; delete a project and run again.

The delete is not guaranteed. SIGKILL, a power cut, or a failed delete call leave the project
behind, and a delete that fails prints a WARNING with the command to run by hand. A scheduled
sweeper elsewhere removes stale CI projects.

## The line to wait for

Every demo app prints one line when its workflow backend will really accept a run:

```
READY: damage-control accepts runs
```

Wait for that, not for `Uvicorn running`. uvicorn opens the port before `diagrid dev run`
has finished wiring the app connection, and a run posted into that gap comes back
`HTTP 500 failed to create workflow instance: context canceled`. Measured on the old
signal: the first POST was refused on every single run, nine out of nine. On the readiness
line, with no retry anywhere, it has been clean on every run since.

The app finds the moment by scheduling a throwaway workflow ten years out — a create,
because only a create is refused during the gap; a state query is answered in 0.1 s while
creates are still failing. It then terminates that instance, waits for the terminate to
land, and purges it, so nothing is left in the project's workflow list for a learner to
trip over. Verified both ways against a live project: with the tidy-up disabled,
`diagrid workflow list` shows `readiness-probe-<pid>` as `pending`; with it, the list is
empty. If the tidy-up ever fails, the app prints one `NOTE:` line with the command to
remove the instance by hand — it does not fail silently.

The probe runs on a daemon thread, so it never delays startup, and it never gives up or
exits the app. After about half a minute of refusals it prints a `STILL WAITING:` line
naming the last error and the usual causes — most often `diagrid agent create
damage-control` not having been run — and keeps probing. See `announce_when_ready` and
`remove_readiness_probe` in any demo's `app.py`.

The scripts wait on `$READY_LINE` from `demo-lib.sh`, and **neither `post_agent_run` nor
`post_crash_run` retries**. A retry here would only hide the race coming back, and a
learner posting by hand gets no retry either.

Measured gap between `Uvicorn running` and the readiness line on LangGraph demo 1:
2.2 s, 5.1 s, 6.1 s over three runs.

## Exit codes

A smoke script that cannot run exits 75 after printing `SKIP: <reason>`. `run-all.sh` shows it
as `SKIP` with the reason, not `PASS`. `project.sh --self-test` exits 0 on a skip.

## The files

| File | What it is |
|---|---|
| `lib.sh` | the harness: the throwaway project, the process tree and the ports |
| `project.sh` | `--self-test`: create a project, check it, delete it, nothing else |
| `run-all.sh` | runs every framework's `smoke-demo<N>.sh` and prints the summary |
| `demo-lib.sh` | helpers shared by the demo scripts: starting a demo with `diagrid dev run`, reading its console log, waiting for the readiness line, and posting to `/agent/run` |
| `smoke-demo<N>.sh` | one demo, end to end against a live project |
| `stability-demo1.sh` | measures how often the agent calls the three tools once each, in order |
| `stability_report.py` | turns what `stability-demo1.sh` recorded into the table and the fraction |
| `test_tools.py`, `conftest.py` | the parity tests: every framework's `tools.py` held to one contract |

## Running

```bash
bash tests/durable-agents/project.sh --self-test    # create and delete a project, nothing else
bash tests/durable-agents/run-all.sh                # every framework, demos 1 and 2
bash tests/durable-agents/run-all.sh --framework langgraph
```

Both smoke scripts and all three frameworks' demos exist, so `run-all.sh` now treats a
missing `smoke-demo<N>.sh` as a FAIL rather than the SKIP it was while they were being
written: a lost file must not report green. A smoke script whose framework has no demo
folder still SKIPs, which is the one case left that means "not written yet". Smoke scripts
take the framework as their first argument and source `lib.sh` and `demo-lib.sh`.

The parity tests need neither a key nor a project, so they run in a fraction of a second:

```bash
cd tests/durable-agents && uv run pytest -v
```

## Measuring the tool sequence

`stability-demo1.sh` answers "does the agent really call the three tools once each, in
order?" with a number instead of a hope. It creates one project, starts the demo once, and
posts the same fault report N times.

```bash
bash tests/durable-agents/stability-demo1.sh langgraph        # 20 runs, the default
bash tests/durable-agents/stability-demo1.sh langgraph 1      # a quick check that it works
```

**`run-all.sh` does not run it**, on purpose: twenty live agent runs cost real money and
about seven minutes. Run it by hand when a framework's demo 1 lands.

**Each framework measures its own fraction.** The number does not transfer between them:
the agent loop belongs to the framework, so CrewAI and Strands have to be measured rather
than assume LangGraph's result. Record the fraction (`20/20`, `18/20`, whatever it is) in
that framework's task report. Below 20, the fix is the system prompt in the demo's `app.py`
— never the assertion.

The probe keeps its evidence under `.stability/<framework>/` (git-ignored): one answer per
run plus the run log, so a fraction can be checked rather than taken on trust. The summary
re-runs over a finished probe without calling the model again:

```bash
cd tests/durable-agents && uv run python stability_report.py .stability/langgraph 20
```

It also reports whether the model ever asked for more than one tool in a single turn, which
is what demo 2's crash lesson rests on. **How much of that each framework can answer is set
by the shape of its response, and the three differ:**

| Framework | Response carries | Did a turn batch? | Widest turn? |
|---|---|---|---|
| LangGraph | `output.messages[*]`, one entry per model turn | yes | yes |
| CrewAI | `iterations`, the number of model turns | yes — fewer turns than tools + 1 | `n/a` |
| Strands | `result` and a flat `tool_calls` list, no turn count | `n/a` | `n/a` |

The `turns` column is one measurement in all three, not one header over two: **model
turns, counting the turn that writes the final answer**, so a clean three-tool run reads
4 whichever framework produced it. `stability_report.py` prints that definition under
every table it writes, because the tables get read side by side.

Strands' body records every tool call the run made but never which model turn asked for it,
and carries no turn count anywhere, so neither half can be read out of it. The turn count
does exist — one `strands_call_model` step per turn in the workflow history, visible in the
Console — but the probe does not save that, and the script will not report a number it does
not have. Where a shape settles nothing the field prints `n/a` rather than `0`: an unparsed
field and a measured zero look identical on the page, and zero is the answer you were
hoping for.

The clean-runs fraction has no such caveat: it comes from the HTTP status, the top-level
`type` field and the order of the `TOOL` lines in the app's own log, which every framework
produces identically.

Runs are capped at 50. Pass `STABILITY_MAX_RUNS` to go higher, deliberately.
