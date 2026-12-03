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

if __name__ == "__main__":
    # serve() starts the workflow runtime and exposes POST /agent/run and
    # GET /agent/run/{workflow_id}. The port comes from the run file.
    runner.serve(port=int(os.environ.get("APP_PORT", "5601")))
