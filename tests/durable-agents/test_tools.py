"""Parity tests: every durable-agents demo app must behave the same.

The track ships the same damage-control agent in three frameworks. The prose in
the assignments is written once, so the code behind it has to agree: the same
three tools, in the same order, with the same deterministic repair-order IDs.
These tests are what keeps the copies honest.

Add a folder to ``APP_DIRS`` and the whole file runs against it. Paths are
relative to ``durable-agents/``.

Run them with:

    cd tests/durable-agents && uv run pytest -v
"""

from __future__ import annotations

import pytest
from conftest import discovered_app_dirs, import_app, load_module, names

APP_DIRS: list[str] = [
    "crewai/demo1-damage-control/damage-control",
    "crewai/demo2-crash-recovery/damage-control",
    "langgraph/demo1-damage-control/damage-control",
    "langgraph/demo2-crash-recovery/damage-control",
    "strands/demo1-damage-control/damage-control",
    "strands/demo2-crash-recovery/damage-control",
]


def test_order_id_is_deterministic(tools):
    assert tools.order_id_for("deck7-plating") == tools.order_id_for("deck7-plating")


def test_order_repair_is_idempotent(tools):
    # Review Focus 1. A crash can land inside a side-effecting tool, so the ID is
    # derived from the fault, never generated.
    assert tools.order_repair("deck7-plating") == tools.order_repair("deck7-plating")


def test_order_id_differs_per_fault(tools):
    assert tools.order_id_for("deck7-plating") != tools.order_id_for("deck3-coolant")


def test_order_id_for_deck7_is_the_documented_value(tools):
    # The tests above only compare a folder against itself, so they would pass
    # happily if one framework's copy derived a different ID. This is the one that
    # pins the value the README, the assignment and the smoke test all print.
    assert tools.order_id_for("deck7-plating") == "RO-6812"


def test_sensor_log_has_the_same_faults_everywhere(tools):
    # The system prompt builds its list of known fault IDs from these keys, so a
    # folder with a different set is a folder with a different prompt.
    assert sorted(tools.SENSOR_LOG) == ["deck3-coolant", "deck7-plating", "deck9-sensor-array"]


def test_unknown_fault_returns_a_readable_answer(tools):
    # Review Focus 4. Never KeyError into the agent loop.
    answer = tools.read_sensor_log("no-such-fault")
    assert "no readings" in answer.lower()


def test_slow_tool_constant(tools):
    assert tools.SLOW_TOOL_SECONDS == 10


def test_missing_api_key_fails_fast(app_dir, monkeypatch):
    # Review Focus 5. Importing app.py without a key must raise one clear message,
    # not reach the agent loop and fail halfway through a run.
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(SystemExit) as e:
        import_app(app_dir)
    assert "OPENAI_API_KEY" in str(e.value)


def test_tool_names_are_identical_across_frameworks():
    # The parity rule: same three names, same order, in every app folder.
    assert all(names(d) == ["read_sensor_log", "check_power_routing", "order_repair"]
               for d in APP_DIRS)


def test_kill_after_seconds_is_clamped_to_the_slow_tool(capsys):
    # The track's whole claim is "TOOL 1 once, TOOL 2 twice, TOOL 3 once". It only holds
    # if the crash lands while check_power_routing is still running. A learner who asks
    # for 30 would otherwise get a crash after the tool had returned, TOOL 2 once on the
    # resumed run, and a lesson that reads false with no error anywhere -- so the value
    # is clamped, and the clamp is announced rather than applied in silence.
    #
    # Only demo 2 arms a crash; demo 1's tools.py has no arm_self_kill, which is why this
    # test walks the demo-2 folders itself instead of taking the parametrized fixture.
    demo2_dirs = [d for d in APP_DIRS if "/demo2-" in d]
    assert len(demo2_dirs) == 3, "expected one demo-2 folder per framework"

    for app_dir in demo2_dirs:
        tools = load_module(app_dir, "tools")
        assert tools.MAX_KILL_AFTER_SECONDS < tools.SLOW_TOOL_SECONDS

        tools.arm_self_kill(30)
        assert tools._self_kill_seconds == tools.MAX_KILL_AFTER_SECONDS
        out = capsys.readouterr().out
        assert "kill_after_seconds=30" in out, f"{app_dir} clamped silently"

        # A value inside the window is left exactly as asked, and None still disarms.
        tools.arm_self_kill(4)
        assert tools._self_kill_seconds == 4
        assert capsys.readouterr().out == ""
        tools.arm_self_kill(None)
        assert tools._self_kill_seconds is None


def test_app_dirs_covers_every_demo_app_in_the_repo():
    # Without this, adding a framework's folders and forgetting this list leaves the
    # whole suite passing while testing nothing about that framework -- the exact
    # drift it exists to catch, hiding behind a green run. The list is still written
    # by hand, so the order of the parametrized tests stays readable; this only
    # refuses to let it fall behind the repo.
    assert sorted(APP_DIRS) == sorted(discovered_app_dirs())
