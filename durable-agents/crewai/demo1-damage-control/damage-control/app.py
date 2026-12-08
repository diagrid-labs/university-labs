"""The damage-control officer as a durable CrewAI agent on Diagrid.

The agent is the familiar loop: ask the model what to do, run the tool it asked
for, hand the result back, and stop when the model answers in prose instead of
calling a tool. CrewAI drives that loop itself, so there is no graph to build --
the agent is its role, its goal, its backstory and its three tools.

What makes it durable is the runner. DaprWorkflowAgentRunner turns the loop into
a Dapr Workflow with two activities: ``call_llm_activity`` for each model turn
and ``execute_tool_activity`` for each tool call. Diagrid checkpoints after every
one of them, so killing this process halfway through resumes at the activity it
was on -- which is what demo 2 is about.

The grain is one checkpoint per tool call, always, however the model batches them:
a turn that asks for two tools at once is two ``execute_tool_activity`` steps, not
one.

Start it with the run file next to this folder, not by hand:

    diagrid dev run -f dev-damage-control.yaml --approve
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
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

from crewai import LLM, Agent  # noqa: E402
from crewai.tools import tool as as_tool  # noqa: E402
from dapr.ext.workflow import DaprWorkflowClient  # noqa: E402
from diagrid.agent.crewai import DaprWorkflowAgentRunner  # noqa: E402

from tools import SENSOR_LOG, TOOLS  # noqa: E402

# The agent name is also the Diagrid App ID, and the folder this file lives in.
# `diagrid agent create damage-control` registers it before the app starts.
AGENT_NAME = "damage-control"
MODEL = "gpt-4.1-mini"

# CrewAI builds the system prompt itself, out of the agent's role, goal and backstory
# and the task's description, so the officer's instructions are split across the three
# fields below rather than written as one block of text. The fault report arrives as
# the task description, from POST /agent/run.
AGENT_ROLE = "the damage-control officer of the ISV Meridian"

AGENT_GOAL = (
    "Handle the fault report in the task by calling each of your three tools exactly "
    "once, in the order your backstory gives, and then writing a short assessment in "
    "plain prose."
)

# The order of the tools is the lesson, so the prompt states it rather than
# leaving it to the model. The known fault IDs come from the sensor log itself,
# so the prompt can never drift from the data.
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

# Module level, so `diagrid dev run` and the tests see the same runner.
runner = DaprWorkflowAgentRunner(agent=agent, name=AGENT_NAME)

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
# purge can fail -- can never block this one by owning the ID it wants.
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
    # No runner.start() here, deliberately. The probe brings its own client and reads
    # nothing off the runner but its workflow_name, so it does not need one -- and must
    # not have one: serve() calls _setup_telemetry() before its lifespan starts the
    # runtime, and starting the runtime early would open its gRPC channel ahead of that
    # instrumentation and lose this demo's traces. serve()'s ordering is left alone.
    #
    # The line below is the one demo 2 writes too, word for word, and it is worth
    # knowing what it is not. DaprWorkflowClient opens its gRPC channel in its
    # constructor, so this one is opened before serve() instruments gRPC, where demo 2's
    # is opened after. That difference is the probe's own throwaway channel and nothing
    # else -- the agent's traces come from the runtime the lifespan starts, which is
    # instrumented in both demos. It is left as it is on purpose: the only way to
    # instrument this channel here would be to call _setup_telemetry() before it, and
    # serve() would then call it a second time. It is not idempotent -- for CrewAI it
    # monkey-patches crewai.telemetry.Telemetry.set_tracer, and a second call wraps the
    # first, so every CrewAI span would be exported twice. One stray span is a better
    # trade than that.
    threading.Thread(
        target=announce_when_ready, args=(DaprWorkflowClient(),), daemon=True
    ).start()
    # serve() starts the workflow runtime and exposes POST /agent/run and
    # GET /agent/run/{workflow_id}. The port comes from the run file.
    runner.serve(port=int(os.environ.get("APP_PORT", "5601")))
