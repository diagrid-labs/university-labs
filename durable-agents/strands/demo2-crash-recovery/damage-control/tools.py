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

Demo 2's copy adds one thing demo 1's does not have: ``arm_self_kill``. It lets
the app crash itself at a known point inside ``check_power_routing``, so the
crash lesson needs neither a second terminal nor a human with fast reflexes.
Everything else in this file is demo 1's, unchanged -- the parity tests hold
both copies to the same contract.
"""

from __future__ import annotations

import hashlib
import os
import threading
import time

# How long check_power_routing takes. Long enough that you can read the log line,
# switch to the other terminal and kill the app while the tool is still running --
# which is exactly what this demo asks you to do. It is also the window the armed
# self-kill fires inside: kill_after_seconds must stay below it, or the crash lands
# after the tool has already returned and there is nothing to resume.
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


# How many seconds into check_power_routing's own run this process should kill itself,
# or None when nothing is armed. app.py writes it through arm_self_kill when a run asks
# for a crash; check_power_routing reads it and clears it.
#
# A plain module-level value is enough. One armed kill takes the whole process down, so
# there is nothing to key by run, and a process that has just started reads None.
_self_kill_seconds: int | None = None

# The largest value arm_self_kill will honour, and the reason there is a ceiling at all:
# the crash has to land while check_power_routing is still running, or there is nothing in
# flight to resume. Ask for 30 and the app would die after the tool had returned, the
# resumed run would show TOOL 2 *once*, and the track's "once, twice, once" arithmetic
# would quietly read false -- a lesson that looks broken rather than a value out of range.
# So the ceiling is published, enforced here, and announced when it bites.
MAX_KILL_AFTER_SECONDS: int = SLOW_TOOL_SECONDS - 1


def arm_self_kill(seconds: int | None) -> None:
    """Ask the next run of check_power_routing to kill this process ``seconds`` into itself.

    Recording only: no timer starts here. The timer starts inside the tool, because the
    tool is the durable activity -- it runs on a real first execution and not when a
    caller merely attaches to a run that already exists. Starting the clock there also
    measures the budget against the tool's own sleep, instead of having to cover the
    model turn and the first tool ahead of it.

    Pass None to disarm.

    Anything above ``MAX_KILL_AFTER_SECONDS`` is clamped to it, with a line in the log.
    Clamping rather than refusing, because this is a teaching demo and the caller's
    intent -- crash this run -- is unambiguous and still servable; printing rather than
    clamping silently, because a value that was not honoured has to be visible to the
    person who chose it.
    """
    global _self_kill_seconds
    if seconds is not None and seconds > MAX_KILL_AFTER_SECONDS:
        print(
            f"NOTE: kill_after_seconds={seconds} is not inside check_power_routing, which "
            f"runs for {SLOW_TOOL_SECONDS}s. Arming {MAX_KILL_AFTER_SECONDS}s instead, so "
            "the crash lands while the tool is still in flight and there is a run to resume.",
            flush=True,
        )
        seconds = MAX_KILL_AFTER_SECONDS
    _self_kill_seconds = seconds


def _kill_this_process_in(seconds: int) -> None:
    """Kill this process ``seconds`` from now, on a background thread.

    ``os._exit``, not ``sys.exit``: sys.exit raises SystemExit, which unwinds through
    uvicorn and runs every shutdown path on the way out. That is a controlled exit
    wearing a crash's name, and a controlled exit is exactly what this demo is not
    about. A daemon thread, so a reader who presses Ctrl+C during the countdown is
    never held hostage by it.
    """

    def kill() -> None:
        time.sleep(seconds)
        print(
            f"CRASH killing this process {seconds}s into check_power_routing, "
            "as asked by kill_after_seconds",
            flush=True,
        )
        os._exit(1)

    threading.Thread(target=kill, daemon=True).start()


def check_power_routing(fault_id: str) -> str:
    """Work out whether power has to be rerouted around a fault. Takes about 10 seconds."""
    global _self_kill_seconds
    # The least obvious line in the track, so read it slowly: the armed value is read
    # and cleared in the same statement, on the way in, before anything can crash.
    #
    # One armed request must produce exactly one kill, and two different things see to
    # that. After the crash it is the process boundary: the value lived in the memory of
    # the process that died, so the restarted app reads None and the activity that runs
    # again -- this one, because Dapr re-runs an activity that was in flight -- arms
    # nothing. Inside one process it is this clear, and nothing else. A Dapr activity
    # can be retried, and the same app can serve another run; without the clear, each
    # of those would read the value still sitting there and arm a kill the caller never
    # asked for. Measured, not assumed: with the clear, a second call to this function
    # starts no second timer thread; with the clear removed, it starts one.
    armed, _self_kill_seconds = _self_kill_seconds, None
    # Printed before the sleep, not after: when the app is killed mid-sleep, this line is
    # already in the log, and the resumed run prints it a second time. Two TOOL 2 lines
    # and one TOOL 1 line is how you see the replay happen.
    #
    # Two lines, because the reader's next move differs. Un-armed, the window is theirs
    # to aim at and they crash the app themselves; armed, the app does it for them, so
    # telling them to kill it would be wrong.
    if armed:
        print(
            f"TOOL 2 check_power_routing fault_id={fault_id} ({SLOW_TOOL_SECONDS}s) "
            f"-- this process kills itself {armed}s from here, as kill_after_seconds asked",
            flush=True,
        )
        _kill_this_process_in(armed)
    else:
        print(
            f"TOOL 2 check_power_routing fault_id={fault_id} ({SLOW_TOOL_SECONDS}s) "
            "-- kill the app now (POST /crash/kill) to watch the run resume",
            flush=True,
        )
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
