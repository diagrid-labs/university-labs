"""Summarise what stability-demo1.sh recorded.

    uv run python stability_report.py .stability/<framework> [runs]

Reads the answers the probe saved and prints one row per run plus the fraction that
goes in the framework's task report. It reads files only, so it can be re-run over a
finished probe without calling the model again.

Two numbers come out of it:

* **clean runs** -- the three tools ran exactly once each, in order, and the workflow
  completed. This is spec risk 9's answer, and it is what the task report quotes.
* **batched turns** -- whether the model ever asked for more than one tool in a single
  turn. For LangGraph that is the question demo 2 rests on: ToolNode is one graph
  node, so two tool calls in one turn become one activity and both tools replay after
  a crash, which would make "TOOL 1 once, TOOL 2 twice" wrong on the page.
"""

from __future__ import annotations

import json
import pathlib
import sys

EXPECTED_ORDER = "123"


def read(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").strip() if path.is_file() else ""


def main() -> int:
    if not 2 <= len(sys.argv) <= 3:
        print(__doc__)
        return 2
    out = pathlib.Path(sys.argv[1])
    runs = int(sys.argv[2]) if len(sys.argv) == 3 else 20
    if not out.is_dir():
        print(f"no probe output in {out}; run stability-demo1.sh first")
        return 1

    clean = 0
    batched = 0
    incomplete = 0
    widest_turn = 0
    rows = []

    for n in range(1, runs + 1):
        code = read(out / f"code-{n}.txt") or "???"
        order = read(out / f"order-{n}.txt")

        status = "no answer"
        max_calls = 0
        turns = 0
        body_text = read(out / f"run-{n}.json")
        if body_text:
            try:
                body = json.loads(body_text)
            except json.JSONDecodeError:
                body = {}
                status = "unparseable"
            if body:
                status = body.get("type", "no type")
                for message in (body.get("output") or {}).get("messages") or []:
                    if message.get("type") == "ai":
                        calls = message.get("tool_calls") or []
                        if calls:
                            turns += 1
                            max_calls = max(max_calls, len(calls))

        ok = code == "200" and status == "workflow_completed" and order == EXPECTED_ORDER
        clean += ok
        incomplete += status != "workflow_completed"
        batched += max_calls > 1
        widest_turn = max(widest_turn, max_calls)
        rows.append((n, code, status, order, turns, max_calls, ok))

    print(f"{'run':>3} {'http':>4} {'status':<20} {'tools':<8} {'turns':>5} {'max/turn':>8}  ok")
    for n, code, status, order, turns, max_calls, ok in rows:
        print(f"{n:>3} {code:>4} {status:<20} {order:<8} {turns:>5} {max_calls:>8}  "
              f"{'yes' if ok else 'NO'}")

    print()
    print(f"clean runs (three tools, once each, in order, workflow_completed): {clean}/{runs}")
    print(f"runs that did not complete: {incomplete}/{runs}")
    print(f"runs where one model turn asked for more than one tool: {batched}/{runs}")
    print(f"largest number of tool calls in a single turn: {widest_turn}")
    return 0 if clean == runs else 1


if __name__ == "__main__":
    sys.exit(main())
