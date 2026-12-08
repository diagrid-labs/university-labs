"""The damage-control officer again, this time with a crash in the middle.

The agent, the model, the prompt and the tools are demo 1's. What is new is that
you can kill this process halfway through a run and start it again, and the run
carries on from where it stopped: the tools that finished replay from the
workflow's history instead of running a second time, and only the tool that was
in flight runs again.

Two things make that visible rather than merely true:

* ``POST /crash/run`` takes the workflow instance ID, so the run you start is the
  run you look up in the Diagrid Console afterwards, under a name you chose.
* ``kill_after_seconds`` arms the crash inside ``check_power_routing`` itself, so
  it lands at a known point in the slow tool rather than wherever your reflexes
  put it. See ``arm_self_kill`` in tools.py.

This is also the one demo that does not call ``runner.serve()``. serve() builds
its own FastAPI app with POST /agent/run and GET /agent/run/{id} on it, and there
is no room on it for the two /crash routes, so this file builds the app itself
and starts the runner from a lifespan instead.

Not calling serve() means doing what it does by hand, all of it: ``_setup_telemetry``
and ``_setup_serve_defaults`` at module level, ``runner.start()`` in the lifespan, and
``runner.graceful_shutdown()`` in a ``finally``. Each is written out below next to the
reason it is there. The routes are the only thing about this demo that differs from
demo 1 -- but they are a real difference, not a cosmetic one, so read the lifespan
rather than assuming it.

Start it with the run file next to this folder, not by hand:

    diagrid dev run -f dev-crash-recovery.yaml --approve
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone


def require_openai_key() -> None:
    """Stop with one clear line when there is no OpenAI key."""
    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit(
            "OPENAI_API_KEY is not set. The damage-control agent calls OpenAI, so "
            "export OPENAI_API_KEY and start it again."
        )


# Checked here, above the imports, on purpose: the agent framework and the OpenAI
# client are slow to import and would otherwise fail deep inside a run, a minute
# in, with a stack trace instead of a sentence.
require_openai_key()

import uvicorn  # noqa: E402
from crewai import LLM, Agent, Task  # noqa: E402
from crewai.tools import tool as as_tool  # noqa: E402
from dapr.ext.workflow import DaprWorkflowClient  # noqa: E402
from diagrid.agent.crewai import DaprWorkflowAgentRunner  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from tools import SENSOR_LOG, TOOLS, arm_self_kill  # noqa: E402

# The agent name is also the Diagrid App ID, and the folder this file lives in.
# `diagrid agent create damage-control` registers it before the app starts.
AGENT_NAME = "damage-control"
MODEL = "gpt-4.1-mini"

# CrewAI builds the system prompt itself, out of the agent's role, goal and backstory
# and the task's description, so the officer's instructions are split across the three
# fields below rather than written as one block of text. The fault report arrives as
# the task description, from POST /crash/run.
AGENT_ROLE = "the damage-control officer of the ISV Meridian"

AGENT_GOAL = (
    "Handle the fault report in the task by calling each of your three tools exactly "
    "once, in the order your backstory gives, and then writing a short assessment in "
    "plain prose."
)

# The order of the tools is the lesson, so the prompt states it rather than
# leaving it to the model. The known fault IDs come from the sensor log itself,
# so the prompt can never drift from the data.
#
# "calling each tool once and waiting for its answer before the next one" is doing less
# work here than it looks. CrewAI's workflow gives every tool call its own
# execute_tool_activity however the model batches them, so a turn that asked for two
# tools at once would still be two checkpoints and the arithmetic below would still
# hold. The instruction stays because the lesson is the order of the tools, not only
# the shape of the checkpoints.
AGENT_BACKSTORY = f"""A fault report has come in. Handle it in exactly this order,
calling each tool once and waiting for its answer before the next one:

1. read_sensor_log  - the recent readings for the fault.
2. check_power_routing - whether power has to be rerouted. It takes about ten
   seconds; that is normal.
3. order_repair - file the repair order and note its ID.

The fault IDs on file are: {", ".join(sorted(SENSOR_LOG))}. Choose the one the
report describes and pass that same fault ID to all three tools.

Then write a short assessment in plain prose: what the sensors show, whether a
reroute is needed, and the repair order ID. Do not call any tool twice and do
not skip one."""

# tools.py holds plain functions so that every framework's copy of this demo can be
# identical. CrewAI's `tool` decorator takes a bare function and reads its name, its
# arguments and its docstring off it, which is everything the model needs to call it.
AGENT_TOOLS = [as_tool(function) for function in TOOLS]

# temperature=0 is asked for here as a statement of intent -- but read this before
# relying on it. diagrid 0.5.5's call_llm_activity calls litellm with the model name,
# the messages and the tool definitions, and nothing else, so the temperature on this
# object is not forwarded and these runs are at OpenAI's default. That is why this
# demo's tool-sequence fraction is measured rather than assumed; see
# tests/durable-agents/README.md.
agent = Agent(
    role=AGENT_ROLE,
    goal=AGENT_GOAL,
    backstory=AGENT_BACKSTORY,
    tools=AGENT_TOOLS,
    llm=LLM(model=MODEL, temperature=0),
)

# What every /crash/run is asked for, and the one field runner.serve() would not let
# this demo choose. Demo 1 gets "A helpful response" because that is what serve() hard
# codes; this demo builds its own Task, so it says the same thing on purpose rather
# than taking the chance to improve on it. Two demos with different prompts would not
# be a crash lesson, they would be two agents.
EXPECTED_OUTPUT = "A helpful response"

# Module level, so `diagrid dev run` and the tests see the same runner.
runner = DaprWorkflowAgentRunner(agent=agent, name=AGENT_NAME)

# The two calls runner.serve() makes for demo 1 before it hands over to uvicorn.
# _setup_telemetry patches CrewAI's own telemetry so its spans reach the collector and
# instruments gRPC -- without it this demo would emit no traces where demo 1 does, on
# the one platform whose Console shows them. _setup_serve_defaults registers the
# factory that turns a bare {"task": "..."} into a full workflow input, which is what
# an orchestrator starting this agent by name would send.
#
# They are underscore-prefixed, which is normally a reason to leave them alone. The
# reason to call them anyway is that the alternative is silently losing demo 1's
# behaviour, and `diagrid` is pinned to an exact version in uv.lock, so neither can
# change under this demo without someone deliberately bumping that pin.
#
# Here rather than in the lifespan, because instrumenting gRPC only affects channels
# opened afterwards -- and the workflow client below opens one.
runner._setup_telemetry()  # noqa: SLF001
runner._setup_serve_defaults()  # noqa: SLF001

# The runner can schedule a run and follow it, but it has no way to say "attach to
# the run that is already there", and that is exactly what the call after the
# restart needs. This client has it: get_workflow_state to see whether the instance
# exists, and wait_for_workflow_completion to wait for one this process did not
# start. dapr.ext.workflow ships inside the `dapr` package pinned in pyproject.toml,
# so it is no extra dependency.
workflow_client = DaprWorkflowClient()

# ---------------------------------------------------------------- readiness ----
# The line to wait for before posting anything. Exactly this text, with no timings
# and nothing else that changes from run to run, because the README quotes it to a
# learner and the smoke tests grep for it.
READY_LINE = f"READY: {AGENT_NAME} accepts runs"

# "Uvicorn running" is the signal everyone reaches for, and it lies. uvicorn opens the
# port as soon as the app is built; `diagrid dev run` only finishes wiring the app
# connection once that port answers, and the workflow backend only accepts new runs
# once that wiring is done. Post in the gap and you get HTTP 500 "failed to create
# workflow instance: context canceled" -- measured on every first POST, nine times out
# of nine, before this existed.
#
# Seconds before the first probe. Probing before the handshake is not merely useless:
# the create blocks for about half a minute instead of failing fast, which would make
# the line late rather than early. Waiting a moment first is cheaper than that.
READY_FIRST_DELAY_SECONDS = 2.0
READY_RETRY_SECONDS = 2.0
# After this many refusals in a row the probe starts saying why, and repeats on that
# cadence. 15 x 2 s is about half a minute: five times the longest healthy wait ever
# measured (6.1 s), so a normal start never prints it and a stuck one never stays quiet.
READY_COMPLAIN_EVERY_ATTEMPTS = 15
# Seconds to let the terminate land before purging. Nothing is waiting on this.
READY_TIDY_TIMEOUT_SECONDS = 10
# Unique per process, so a probe left behind by an earlier process -- a terminate or a
# purge can fail -- can never block this one by owning the ID it wants. This demo
# is restarted on purpose, so that earlier process is the normal case here.
READY_PROBE_ID = f"readiness-probe-{os.getpid()}"


def remove_readiness_probe(client: DaprWorkflowClient) -> None:
    """Delete the probe instance, and say so in one line when it cannot be deleted.

    The wait between the terminate and the purge is not optional. terminate only
    *enqueues* a terminate message -- the SDK's own docstring says so and points at this
    exact wait -- and a purge is legal only on an instance that has reached a terminal
    state, so without it the purge races a message that may not have been processed.

    Measured with this function disabled: the probe stays in `diagrid workflow list` as
    `pending` for the life of the project, sitting next to the learner's own run. With
    it: the list is empty. That is the whole reason it exists.
    """
    try:
        client.terminate_workflow(READY_PROBE_ID)
        try:
            client.wait_for_workflow_completion(
                READY_PROBE_ID,
                fetch_payloads=False,
                timeout_in_seconds=READY_TIDY_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            # The wait gives the purge its best chance; it does not get to veto it.
            # A terminate that has not landed inside the budget may well have landed by
            # the time the purge call arrives, and a purge refused on an instance that
            # is still running costs one call and ends up in the NOTE below. Skipping
            # the purge guarantees the leftover instance this function exists to
            # prevent -- and purging without any wait at all, which is what this code
            # did before the wait was added, won that race on every run it was tried on.
            pass
        client.purge_workflow(READY_PROBE_ID)
    except Exception as error:  # noqa: BLE001 - a leftover probe is untidy, not fatal
        print(
            f"NOTE: could not remove the readiness probe {READY_PROBE_ID}: {error}. "
            "It is harmless -- it is scheduled ten years out and will never run -- but "
            "it will show up in the workflow list. Remove it with: "
            f"diagrid workflow purge --id {AGENT_NAME} --instance-id {READY_PROBE_ID}",
            flush=True,
        )


def announce_when_ready(client: DaprWorkflowClient) -> None:
    """Print READY_LINE once the workflow backend will really accept a run.

    Only a create can answer that question. A state query is answered long before a
    create is -- measured: `get_workflow_status` came back in 0.1 s while creates were
    still being refused -- so this schedules a throwaway run ten years out, where no
    worker will ever pick it up, and then removes it again.

    It runs on a daemon thread and never blocks startup, which is the whole trick: the
    readiness it waits for cannot happen until this app's port is already answering, so
    a probe that waited inline would deadlock against its own precondition. Being a
    daemon thread it also outlives runner.shutdown() and ends only with the process,
    which is why everything in here tolerates a client that is going away.

    It never gives up and never kills the app. A refusal that is not transient is the
    learner's to fix, and exiting would take the explanation off their screen -- so
    after half a minute of refusals it prints what went wrong instead, and keeps going.
    """
    time.sleep(READY_FIRST_DELAY_SECONDS)
    attempts = 0
    while True:
        try:
            client.schedule_new_workflow(
                runner.workflow_name,
                instance_id=READY_PROBE_ID,
                start_at=datetime.now(timezone.utc) + timedelta(days=3650),
            )
            break
        except Exception as error:  # noqa: BLE001 - any refusal means "not yet"
            attempts += 1
            if attempts % READY_COMPLAIN_EVERY_ATTEMPTS == 0:
                print(
                    f"STILL WAITING: the workflow backend has refused {attempts} "
                    f"attempts to start a run. Last error: {error}. The usual causes "
                    f"are no agent named {AGENT_NAME} in this project (create it with "
                    f"`diagrid agent create {AGENT_NAME}`), the wrong project "
                    "selected, or an expired Diagrid login. Still trying.",
                    flush=True,
                )
            time.sleep(READY_RETRY_SECONDS)
    # The line first. The question it was asked is answered, and the tidy-up after it is
    # this thread's business, not the learner's.
    print(READY_LINE, flush=True)
    remove_readiness_probe(client)


# How long POST /crash/run waits for an answer before telling the caller to ask
# again. Comfortably above check_power_routing's ten seconds, so the first call is
# still blocked when the crash lands.
CRASH_WAIT_SECONDS = int(os.environ.get("CRASH_WAIT_SECONDS", "120"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Tie the Dapr Workflow runtime to the server's own life.

    This is what runner.serve() does for demo 1, written out, because this app owns
    its FastAPI instance. Starting before the yield means uvicorn only opens the
    port once the runtime is up, so no request can reach an unstarted runner. The
    try/finally is serve()'s too: without it an exception or a cancellation through the
    yield would skip the shutdown entirely. serve()'s other two startup calls are made
    at module level above, next to the comment explaining why they are there and not
    here. That is every part of serve()'s *startup and shutdown* accounted for. Its
    routes are a different matter: serve() also registers POST /agent/run, GET
    /agent/run/{id} and, when it is given pub/sub arguments, a Dapr subscription
    endpoint. This demo registers none of them and offers /crash/run instead, which is
    the whole reason it builds its own app -- see the module docstring.

    The runtime being up is still not the same as the backend accepting runs, and
    nothing here can wait for that: `diagrid dev run` only finishes wiring the app
    connection once this app's port is open and answering, so a wait in this lifespan
    deadlocks against its own precondition. Measured: a create-probe here was refused
    for its whole 120 s budget and the app never served at all. So the probe goes on a
    daemon thread that outlives this function, and announces itself when it succeeds.
    """
    runner.start()
    # The line below is the one demo 1 writes too, word for word, and it is worth
    # knowing what it is not. DaprWorkflowClient opens its gRPC channel in its
    # constructor, so this one is opened after _setup_telemetry() instrumented gRPC,
    # where demo 1's -- which cannot call _setup_telemetry() early, because serve()
    # would then call it a second time -- is opened before. That difference is the
    # probe's own throwaway channel and nothing else: the agent's traces come from the
    # runtime runner.start() just started, which is instrumented in both demos.
    #
    # Its own client, not the workflow_client above, although that one is right there.
    # The probe terminates and purges an instance and then ends with the process; the
    # client /crash/run attaches with has to outlive every call that uses it. Keeping
    # them apart is why announce_when_ready can be the same function in both demos.
    threading.Thread(
        target=announce_when_ready, args=(DaprWorkflowClient(),), daemon=True
    ).start()
    try:
        yield
    finally:
        # graceful_shutdown, not shutdown: it is what serve()'s own lifespan calls, and
        # it is the same idempotent cleanup reached on SIGINT and SIGTERM.
        await runner.graceful_shutdown()


app = FastAPI(lifespan=lifespan)


class CrashRunRequest(BaseModel):
    """The body of POST /crash/run."""

    # Optional so a missing id comes back as this demo's own 400 and its own body,
    # rather than FastAPI's 422 in a different shape.
    id: str | None = None
    prompt: str = "Hull plating alarm on deck 7"
    # Seconds into check_power_routing at which the app kills ITSELF, so the crash
    # needs neither a second terminal nor a human racing a ten-second window.
    # Leave it out and nothing is armed: crash the app yourself with POST /crash/kill.
    kill_after_seconds: int | None = None


def crash_response(
    instance_id: str | None,
    result: object = None,
    message: str | None = None,
    status_code: int = 200,
) -> JSONResponse:
    """The one response shape this endpoint returns, whatever happened.

    All three fields are always present: ``result`` carries the agent's answer and
    ``message`` says anything the caller needs to know about where that answer came
    from. A 400, a 202 and a 500 carry only a message.
    """
    return JSONResponse(
        status_code=status_code,
        content={"id": instance_id, "result": result, "message": message},
    )


@app.post("/crash/run")
async def crash_run(request: CrashRunRequest) -> JSONResponse:
    """Run the agent under a workflow instance ID you choose, and wait for its answer.

    Post it twice with the same ID and you get two different things, which is the
    point. The first call schedules the run. The second one -- the one you make after
    the crash and the restart -- finds the instance already there, attaches to it and
    hands back the answer it recorded, saying so in ``message``. It never starts a
    second run under that ID, and it never passes a recorded answer off as a fresh one.
    """
    if not request.id or not request.id.strip():
        return crash_response(request.id, message="id is required", status_code=400)

    run_id = request.id.strip()
    try:
        # to_thread throughout: these calls block, and blocking the event loop here
        # would leave POST /crash/kill unanswerable for the length of a run.
        existing = await asyncio.to_thread(workflow_client.get_workflow_state, run_id)
        if existing is None:
            # run_async schedules the workflow and then polls it. Advance it once so
            # the scheduling happens, then close it: the wait below is the blocking
            # part, and it is the same wait the call after the restart uses.
            #
            # CrewAI's run_async takes a Task and a required session_id, so the fault
            # report is wrapped in the Task that serve() would otherwise have built,
            # with the same expected_output serve() hard codes. session_id is the run
            # ID too: one session, one run, one thing to type into the Console.
            stream = runner.run_async(
                task=Task(
                    description=request.prompt,
                    expected_output=EXPECTED_OUTPUT,
                    agent=agent,
                ),
                session_id=run_id,
                workflow_id=run_id,
            )
            await anext(stream)
            await stream.aclose()
            # Only on this branch, so a call that attaches cannot arm anything. And on
            # every call that reaches it, because a request without the field records
            # None and disarms: a value left behind by an earlier run must never be
            # picked up by a run that did not ask for it. tools.py explains why the
            # tool, not this handler, starts the clock.
            arm_self_kill(
                request.kill_after_seconds
                if request.kill_after_seconds and request.kill_after_seconds > 0
                else None
            )
        else:
            print(
                f"ATTACH run {run_id} already exists ({existing.runtime_status}); "
                "waiting for its answer instead of starting a second run",
                flush=True,
            )

        state = await asyncio.to_thread(
            workflow_client.wait_for_workflow_completion,
            run_id,
            timeout_in_seconds=CRASH_WAIT_SECONDS,
        )
    except TimeoutError:
        # Not a failure: the run is still going. Post the same body again to attach
        # to it and collect the answer.
        return crash_response(
            run_id,
            message=f"run {run_id} is still running; post the same request again to attach",
            status_code=202,
        )
    except Exception as error:  # noqa: BLE001 - the caller gets the reason, whatever it is
        print(f"ERROR crash run {run_id}: {error}", flush=True)
        return crash_response(run_id, message=str(error), status_code=500)

    # The wait returns on any terminal state, and a failed or terminated run has no
    # output at all, so both of these are read before the output is: json.loads(None)
    # would surface the real cause as a JSON decoding error.
    if state is None:
        return crash_response(
            run_id, message=f"run {run_id} has no recorded state", status_code=500
        )
    status = str(state.runtime_status)
    if "COMPLETED" not in status:
        return crash_response(
            run_id, message=f"run {run_id} ended as {status}", status_code=500
        )

    # CrewAI's workflow returns {"final_response": ..., "messages": [...],
    # "iterations": ..., "status": ...}, with no outer "output" key, so the
    # `.get("output", payload)` hands back the whole thing. Either way ``result`` is
    # the agent's answer with its working shown -- the prose in final_response and,
    # under it, the message history the tools wrote into.
    payload = json.loads(state.serialized_output)
    result = payload.get("output", payload)
    if existing is not None:
        # The answer is real, but it is not new, and a learner re-running the same ID
        # has to be able to tell. Saying which run it came from and what state that
        # run is in is the difference between "here is your answer" and "this run
        # already exists and here is the answer it recorded".
        return crash_response(
            run_id,
            result=result,
            message=f"run {run_id} already exists and is {status}; "
            "this is the answer it recorded, not a new run",
        )
    return crash_response(run_id, result=result)


@app.post("/crash/kill")
async def crash_kill() -> None:
    """Kill this process outright, the way a crashing worker goes.

    Demo scaffolding. Do not copy it into a real service: it is an unauthenticated
    endpoint that terminates the process, and it exists here only to make a crash
    reproducible on command.

    There is no response. The process is gone before one can be written, so the
    caller sees a connection reset -- which is what a crash looks like from outside.
    """
    print("CRASH /crash/kill killing this process to simulate a worker crash", flush=True)
    # os._exit, not sys.exit: sys.exit raises SystemExit, which unwinds through
    # uvicorn and runs the shutdown paths on the way out. That is a controlled exit,
    # which is the opposite of what this demo simulates.
    os._exit(1)


# ------------------------------------------------------------- probe noise ----
# Diagrid probes this app's connection every few seconds with GET /, and uvicorn
# writes an access-log line for every request it serves. No demo in this track serves
# a / route, so left alone that is a 404 line every few seconds in the terminal you
# read the TOOL lines out of. This drops those lines and only those: your own POST is
# still logged, and so is a 404 on any other path, because a request you made and got
# wrong is not noise. The probe still gets its 404, which is the honest answer to a
# route that does not exist, and a fine way to check from outside that the app is up.
class QuietRootProbe(logging.Filter):
    """Drop uvicorn's access-log line for GET /, which is only Diagrid probing."""

    def filter(self, record: logging.LogRecord) -> bool:
        # The access record's args are (client, method, path, http_version, status).
        args = record.args
        return not (
            isinstance(args, tuple)
            and len(args) >= 3
            and args[1] == "GET"
            and args[2] == "/"
        )


# Added before the server starts, which is what makes it stick: uvicorn configures
# logging as it starts, and that replaces this logger's handlers but not its filters.
logging.getLogger("uvicorn.access").addFilter(QuietRootProbe())


if __name__ == "__main__":
    # The port comes from the run file, the same as demo 1's.
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("APP_PORT", "5601")))
