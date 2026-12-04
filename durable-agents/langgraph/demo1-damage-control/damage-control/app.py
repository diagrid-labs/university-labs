"""The damage-control officer as a durable LangGraph agent on Diagrid.

The graph is the familiar two-node agent loop: the officer node asks the model
what to do, the tools node runs what it asked for, and the loop ends when the
model answers in prose instead of calling a tool.

What makes it durable is the runner. DaprWorkflowGraphRunner turns the graph
into a Dapr Workflow and every node into an activity, so Diagrid checkpoints the
conversation after each node. Kill this process halfway through and the workflow
picks up at the node it was on -- which is what demo 2 is about.

Start it with the run file next to this folder, not by hand:

    uv run diagrid dev run -f dev-damage-control.yaml --approve
"""

from __future__ import annotations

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

from dapr.ext.workflow import DaprWorkflowClient  # noqa: E402
from diagrid.agent.langgraph import DaprWorkflowGraphRunner  # noqa: E402
from langchain_core.messages import SystemMessage  # noqa: E402
from langchain_core.tools import tool as as_tool  # noqa: E402
from langchain_openai import ChatOpenAI  # noqa: E402
from langgraph.graph import END, START, MessagesState, StateGraph  # noqa: E402
from langgraph.prebuilt import ToolNode  # noqa: E402

from tools import SENSOR_LOG, TOOLS  # noqa: E402

# The agent name is also the Diagrid App ID, and the folder this file lives in.
# `diagrid agent create damage-control` registers it before the app starts.
AGENT_NAME = "damage-control"
MODEL = "gpt-4o-mini"

# The order of the tools is the lesson, so the prompt states it rather than
# leaving it to the model. The known fault IDs come from the sensor log itself,
# so the prompt can never drift from the data.
SYSTEM_PROMPT = f"""You are the damage-control officer of the ISV Meridian.

A fault report has come in. Handle it in exactly this order, calling each tool
once and waiting for its answer before the next one:

1. read_sensor_log  - the recent readings for the fault.
2. check_power_routing - whether power has to be rerouted. It takes about ten
   seconds; that is normal.
3. order_repair - file the repair order and note its ID.

The fault IDs on file are: {", ".join(sorted(SENSOR_LOG))}. Choose the one the
report describes and pass that same fault ID to all three tools.

Then write a short assessment in plain prose: what the sensors show, whether a
reroute is needed, and the repair order ID. Do not call any tool twice and do
not skip one."""

# tools.py holds plain functions so that every framework's copy of this demo can
# be identical. Here LangChain reads each one's name, arguments and docstring and
# turns it into a tool the model can call.
AGENT_TOOLS = [as_tool(function) for function in TOOLS]

model = ChatOpenAI(model=MODEL, temperature=0).bind_tools(AGENT_TOOLS)


def officer(state: MessagesState) -> dict:
    """Ask the model for the next move: a tool call, or the final assessment."""
    answer = model.invoke([SystemMessage(SYSTEM_PROMPT), *state["messages"]])
    return {"messages": [answer]}


def next_step(state: MessagesState) -> str:
    """Run the tools the model asked for, or finish when it asked for none."""
    last_message = state["messages"][-1]
    return "tools" if getattr(last_message, "tool_calls", None) else END


builder = StateGraph(MessagesState)
builder.add_node("officer", officer)
# ToolNode runs the tool calls in the model's last message. It is one graph node,
# so Diagrid records one checkpoint per round of tool calls.
builder.add_node("tools", ToolNode(AGENT_TOOLS))
builder.add_edge(START, "officer")
builder.add_conditional_edges("officer", next_step, {"tools": "tools", END: END})
builder.add_edge("tools", "officer")

# Module level, so `diagrid dev run` and the tests see the same runner.
runner = DaprWorkflowGraphRunner(graph=builder.compile(), name=AGENT_NAME)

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
# Unique per process, so a probe left behind by an earlier process -- a terminate or a
# purge can fail -- can never block this one by owning the ID it wants.
READY_PROBE_ID = f"readiness-probe-{os.getpid()}"


def announce_when_ready(client: DaprWorkflowClient) -> None:
    """Print READY_LINE once the workflow backend will really accept a run.

    Only a create can answer that question. A state query is answered long before a
    create is -- measured: `get_workflow_status` came back in 0.1 s while creates were
    still being refused -- so this schedules a throwaway run ten years out, where no
    worker will ever pick it up, and then terminates and purges it.

    It runs on a daemon thread and never blocks startup, which is the whole trick: the
    readiness it waits for cannot happen until this app's port is already answering, so
    a probe that waited inline would deadlock against its own precondition.
    """
    time.sleep(READY_FIRST_DELAY_SECONDS)
    while True:
        try:
            client.schedule_new_workflow(
                runner.workflow_name,
                instance_id=READY_PROBE_ID,
                start_at=datetime.now(timezone.utc) + timedelta(days=3650),
            )
            break
        except Exception:  # noqa: BLE001 - any refusal means "not yet"; keep probing
            time.sleep(READY_RETRY_SECONDS)
    # Best effort. The probe has already answered the only question it was asked, and a
    # decade-out instance that outlives the tidy-up costs nothing, so a failure here
    # must not swallow the line the learner is waiting for.
    for tidy in (client.terminate_workflow, client.purge_workflow):
        try:
            tidy(READY_PROBE_ID)
        except Exception:  # noqa: BLE001
            pass
    print(READY_LINE, flush=True)


if __name__ == "__main__":
    # start() before serve(), so the probe below has a started runtime to probe. It is
    # idempotent (`if self._started: return`), so serve()'s own lifespan still calls it.
    runner.start()
    threading.Thread(
        target=announce_when_ready, args=(DaprWorkflowClient(),), daemon=True
    ).start()
    # serve() starts the workflow runtime and exposes POST /agent/run and
    # GET /agent/run/{workflow_id}. The port comes from the run file.
    runner.serve(port=int(os.environ.get("APP_PORT", "5601")))
