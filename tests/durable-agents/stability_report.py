"""Summarise what stability-demo1.sh recorded.

    uv run python stability_report.py .stability/<framework> [runs]

Reads the answers the probe saved and prints one row per run plus the fraction that
goes in the framework's task report. It reads files only, so it can be re-run over a
finished probe without calling the model again.

Two numbers come out of it, and they are not equally portable:

* **clean runs** -- the three tools ran exactly once each, in order, and the workflow
  completed. This is spec risk 9's answer and it is what the task report quotes. It is
  shape-independent: it comes from the HTTP status, the top-level ``type`` field and
  the order of the TOOL lines in the app's own log, all of which every framework
  produces identically.

* **batched turns** -- whether the model ever asked for more than one tool in a single
  turn. For LangGraph that is the question demo 2 rests on: ToolNode is one graph node,
  so two tool calls in one turn become one activity and both tools replay after a
  crash, which would make "TOOL 1 once, TOOL 2 twice" wrong on the page.

  **This one is read out of LangGraph's response schema** (``output.messages[*]`` with
  ``type == "ai"`` and ``tool_calls``). CrewAI and Strands answer in their own shapes,
  and nothing here parses those. So when no turns are found at all, this reports
  ``n/a`` rather than ``0``: an unparsed field and a measured zero look the same on the
  page, and the zero is the answer a later task is hoping for, which is exactly how a
  wrong number gets believed. Teaching this script a framework's schema is the work; it
  is not done by pointing it at one.
"""

from __future__ import annotations

import json
import pathlib
import sys

EXPECTED_ORDER = "123"
# Keep the ASCII hyphen in this string: do not change it to an em dash. This prints to
# a Windows console, where an em dash arrives as a replacement character, and a line
# that looks like mojibake stops reading as a deliberate answer -- which is the whole
# point of saying n/a instead of 0.
NOT_MEASURED = "n/a - no messages parsed (this field is LangGraph-shaped)"


def read(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").strip() if path.is_file() else ""


def main() -> int:
    if not 2 <= len(sys.argv) <= 3:
        print(__doc__)
        return 2
    out = pathlib.Path(sys.argv[1])
    runs = int(sys.argv[2]) if len(sys.argv) == 3 else 20
    if runs < 1:
        print("runs must be at least 1")
        return 2
    if not out.is_dir():
        print(f"no probe output in {out}; run stability-demo1.sh first")
        return 1

    context = read(out / "context.txt")
    if context:
        print(context)
        print()

    clean = 0
    batched = 0
    incomplete = 0
    widest_turn = 0
    turns_parsed = 0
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
                body = None
                status = "unparseable"
            # Everything below is typed defensively on purpose. Only the LangGraph
            # shape is known; another framework may answer with `output` as a plain
            # string, or with messages that are not dicts, and a crash here would
            # take the clean-runs fraction down with it -- and that half is
            # framework-independent and worth having. An unknown shape should fall
            # through to the n/a path with its fraction intact, not blow up.
            if isinstance(body, dict):
                status = str(body.get("type", "no type"))
                output = body.get("output")
                messages = output.get("messages") if isinstance(output, dict) else None
                for message in messages if isinstance(messages, list) else []:
                    if not isinstance(message, dict) or message.get("type") != "ai":
                        continue
                    calls = message.get("tool_calls")
                    if isinstance(calls, list) and calls:
                        turns += 1
                        max_calls = max(max_calls, len(calls))
            elif body is not None:
                status = "unexpected shape"

        ok = code == "200" and status == "workflow_completed" and order == EXPECTED_ORDER
        clean += ok
        incomplete += status != "workflow_completed"
        batched += max_calls > 1
        widest_turn = max(widest_turn, max_calls)
        turns_parsed += turns
        rows.append((n, code, status, order, turns, max_calls, ok))

    # No turn parsed in any run means the response shape was not understood, not that
    # the model never batched. Say so instead of printing a zero.
    measured = turns_parsed > 0

    print(f"{'run':>3} {'http':>4} {'status':<20} {'tools':<8} {'turns':>5} {'max/turn':>8}  ok")
    for n, code, status, order, turns, max_calls, ok in rows:
        shown = str(max_calls) if measured else "-"
        print(f"{n:>3} {code:>4} {status:<20} {order:<8} {turns:>5} {shown:>8}  "
              f"{'yes' if ok else 'NO'}")

    print()
    print(f"clean runs (three tools, once each, in order, workflow_completed): {clean}/{runs}")
    print(f"runs that did not complete: {incomplete}/{runs}")
    if measured:
        print(f"runs where one model turn asked for more than one tool: {batched}/{runs}")
        print(f"largest number of tool calls in a single turn: {widest_turn}")
    else:
        print(f"runs where one model turn asked for more than one tool: {NOT_MEASURED}")
        print(f"largest number of tool calls in a single turn: {NOT_MEASURED}")
    return 0 if clean == runs else 1


if __name__ == "__main__":
    sys.exit(main())
