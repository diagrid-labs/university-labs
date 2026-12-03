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
from conftest import import_app, names

APP_DIRS: list[str] = [
    "langgraph/demo1-damage-control/damage-control",
]


def test_order_id_is_deterministic(tools):
    assert tools.order_id_for("deck7-plating") == tools.order_id_for("deck7-plating")


def test_order_repair_is_idempotent(tools):
    # Review Focus 1. A crash can land inside a side-effecting tool, so the ID is
    # derived from the fault, never generated.
    assert tools.order_repair("deck7-plating") == tools.order_repair("deck7-plating")


def test_order_id_differs_per_fault(tools):
    assert tools.order_id_for("deck7-plating") != tools.order_id_for("deck3-coolant")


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
