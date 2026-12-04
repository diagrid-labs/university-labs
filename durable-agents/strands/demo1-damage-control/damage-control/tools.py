"""The damage-control officer's three tools.

The ISV Meridian's damage-control officer handles a fault report in three steps:
read the sensor log for the deck, work out whether power has to be rerouted, and
file the repair order. That is one tool each, and the middle one is slow on
purpose -- it is the window the crash demo kills the process in.

This module is plain Python: no agent framework, no LLM client, no Dapr. The
framework wiring lives in app.py, which binds the functions in ``TOOLS`` as the
agent's tools, in that order. Keeping the tools framework-free is what lets the
CrewAI, LangGraph and Strands versions of this demo share one identical file,
and lets ``tests/durable-agents/test_tools.py`` check them all without
installing a single agent framework.
"""

from __future__ import annotations

import hashlib
import time

# How long check_power_routing takes. Long enough that you can read the log line,
# switch to the other terminal and kill the app while the tool is still running --
# which is exactly what demo 2 asks you to do.
SLOW_TOOL_SECONDS: int = 10

# The readings the hull sensors have filed per fault. A real officer would query
# the ship's telemetry; a demo ships the answers so every run tells the same story.
SENSOR_LOG: dict[str, list[str]] = {
    "deck7-plating": [
        "hull stress 0.42 kPa above nominal at frame 12",
        "micro-fracture detected, 3.1 cm, not propagating",
        "atmosphere seal holding at 101.1 kPa",
    ],
    "deck3-coolant": [
        "coolant pressure down 18% in loop B",
        "power conduit C-4 reading intermittent",
        "loop A carrying full thermal load",
    ],
    "deck9-sensor-array": [
        "lateral array returning stale bearings",
        "array heater drawing 240% of rated power",
        "backup array nominal",
    ],
}


def order_id_for(fault_id: str) -> str:
    """The repair order ID for a fault. Always the same ID for the same fault.

    This is the point of the whole track. Dapr runs an activity *at least* once,
    so a tool that was in flight when the process died runs again when the
    workflow resumes. If this function generated an ID -- a counter, a random
    number, a timestamp -- the ship would end up with two repair orders for one
    crack in the hull. Deriving the ID from the fault instead makes the second
    call produce the first call's answer, so a replay is harmless.

    Note that the digest comes from hashlib, not from Python's built-in hash():
    hash() is salted per process, so it would hand the restarted app a different
    answer than the one that crashed -- the exact bug this guards against.
    """
    digest = hashlib.sha256(fault_id.encode("utf-8")).hexdigest()
    return f"RO-{int(digest[:8], 16) % 10000:04d}"


def read_sensor_log(fault_id: str) -> str:
    """Return the recent sensor readings for a fault, for example 'deck7-plating'."""
    print(f"TOOL 1 read_sensor_log fault_id={fault_id}", flush=True)
    readings = SENSOR_LOG.get(fault_id)
    if not readings:
        # An unknown fault ID is an answer, not an exception. A tool that raises
        # ends the agent's run; a tool that explains itself lets the agent say
        # what went wrong.
        known = ", ".join(sorted(SENSOR_LOG))
        return f"No readings on file for {fault_id}. Known fault IDs: {known}."
    return f"Sensor log for {fault_id}: " + "; ".join(readings) + "."


def check_power_routing(fault_id: str) -> str:
    """Work out whether power has to be rerouted around a fault. Takes about 10 seconds."""
    # Printed before the sleep, not after: when demo 2 kills the app mid-sleep,
    # this line is already in the log, and the resumed run prints it a second time.
    # Two TOOL 2 lines and one TOOL 1 line is how you see the replay happen.
    print(f"TOOL 2 check_power_routing fault_id={fault_id} ({SLOW_TOOL_SECONDS}s)", flush=True)
    time.sleep(SLOW_TOOL_SECONDS)
    readings = SENSOR_LOG.get(fault_id, [])
    if any("power" in reading or "conduit" in reading for reading in readings):
        return (
            f"Power reroute required for {fault_id}: the readings show a power "
            f"conduit involved in the fault."
        )
    return f"Power reroute not required for {fault_id}: no power path runs through the fault."


def order_repair(fault_id: str) -> str:
    """File a repair order for a fault and return its order ID."""
    order_id = order_id_for(fault_id)
    print(f"TOOL 3 order_repair fault_id={fault_id} order_id={order_id}", flush=True)
    return f"Repair order {order_id} filed for {fault_id}."


# The agent's tools, in the order it should use them. app.py hands this list to
# the framework unchanged, and test_tools.py asserts the three names and their
# order are identical in every framework's copy of this demo.
TOOLS = [read_sensor_log, check_power_routing, order_repair]
