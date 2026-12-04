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

  **How much of that question an answer can settle depends on the framework's response
  shape**, and the three ship three shapes. Each is read for what it really carries,
  and nothing is inferred past that:

  - **LangGraph** answers with ``output.messages[*]``. Every assistant message is one
    model turn, so both halves are readable: whether a turn batched, and how wide the
    widest one was.
  - **CrewAI** answers with ``final_response``, ``iterations`` and ``status``, and no
    message history at all -- there is nothing to walk. But ``iterations`` counts the
    passes of the agent loop, which is the number of model turns, and a clean run of
    N tools one per turn takes N + 1 of them (one per tool, plus the turn that writes
    the prose). So ``iterations < tools + 1`` says a turn batched. It does not say how
    wide, so that half stays ``n/a``.
  - **Strands** answers with ``result`` and a flat ``tool_calls`` list: every tool call
    the run made, in order, with no record of which model turn asked for it, and no
    turn count anywhere in the body. Neither half of the question can be answered from
    it. The turn count does exist in the workflow history -- one
    ``strands_call_model`` step per turn, visible in the Diagrid Console -- but the
    probe does not save that, so this script will not pretend to have it.

  When a shape settles nothing, this reports ``n/a`` rather than ``0``: an unparsed
  field and a measured zero look the same on the page, and the zero is the answer a
  reader is hoping for, which is exactly how a wrong number gets believed.

**The ``turns`` column is one measurement, not one header over two.** LangGraph's count
and CrewAI's ``iterations`` are both "model turns, including the turn that writes the
final answer", so a clean three-tool run reads 4 in either. That cost one line: the
LangGraph parse counts every assistant message rather than only the ones carrying
``tool_calls``, which used to make the same run read 3 there and 4 here -- a difference
no reader could see, in tables that get printed side by side. ``batched`` is derived
before any of that and is unaffected: for LangGraph from the widest turn, for CrewAI
from ``iterations`` against CrewAI's own convention, which this did not change.
``TURNS_LEGEND`` prints the definition under every table, so the header is defined on
the page and not only here.
"""

from __future__ import annotations

import json
import pathlib
import sys

EXPECTED_ORDER = "123"
# Keep the ASCII hyphen in these strings: do not change it to an em dash. They print to
# a Windows console, where an em dash arrives as a replacement character, and a line
# that looks like mojibake stops reading as a deliberate answer -- which is the whole
# point of saying n/a instead of 0.
NOT_MEASURED = "n/a - no turn count in this response shape (no messages, no iterations)"
NOT_MEASURED_WIDEST = "n/a - iterations says whether a turn batched, not how wide"
# Printed under the table. A column header that means one thing in one framework's
# report and another thing in the next one's is worse than no column, because the two
# tables get read side by side -- so the header is defined on the page rather than in
# this file's source. The definition below is what both parses are normalised to:
# LangGraph's count includes the assistant message that carries no tool call, and
# CrewAI's `iterations` already did. A clean three-tool run reads 4 in both.
TURNS_LEGEND = (
    "turns    = model turns: one per call to the model, including the turn that writes\n"
    "           the final answer. A clean three-tool run is 4. '-' means this response\n"
    "           shape carries no turn count.\n"
    "max/turn = tool calls in the widest single turn; '-' when the body has no\n"
    "           per-turn records to measure it from.\n"
    "batched  = did any one turn ask for more than one tool; '-' when it cannot be told."
)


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
    decided = 0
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
        iterations = None
        body_text = read(out / f"run-{n}.json")
        if body_text:
            try:
                body = json.loads(body_text)
            except json.JSONDecodeError:
                body = None
                status = "unparseable"
            # Everything below is typed defensively on purpose. A framework may answer
            # with `output` as a plain string, with messages that are not dicts, or
            # with an `iterations` that is not a number, and a crash here would take
            # the clean-runs fraction down with it -- and that half is
            # framework-independent and worth having. An unknown shape should fall
            # through to the n/a path with its fraction intact, not blow up.
            if isinstance(body, dict):
                status = str(body.get("type", "no type"))
                output = body.get("output")
                messages = output.get("messages") if isinstance(output, dict) else None
                for message in messages if isinstance(messages, list) else []:
                    if not isinstance(message, dict) or message.get("type") != "ai":
                        continue
                    # Every assistant message is one model turn, whether or not it
                    # asked for a tool. Counting only the tool-calling ones would
                    # leave out the turn that writes the final answer -- and
                    # CrewAI's `iterations` counts that turn, so the two numbers
                    # would be off by one from each other in the same column. See
                    # TURNS_LEGEND.
                    turns += 1
                    calls = message.get("tool_calls")
                    if isinstance(calls, list) and calls:
                        max_calls = max(max_calls, len(calls))
                value = body.get("iterations")
                # `not isinstance(value, bool)`: True is an int in Python, and a field
                # that turned into a flag must not be counted as one iteration.
                if isinstance(value, int) and not isinstance(value, bool):
                    iterations = value
            elif body is not None:
                status = "unexpected shape"

        # Did one model turn ask for more than one tool? None means this response
        # shape cannot say, which is not the same as no.
        if turns:
            run_batched = max_calls > 1
        elif iterations is not None:
            # One tool per turn takes one turn per tool plus the turn that answers in
            # prose. Fewer turns than that means at least one turn carried two tools.
            run_batched = iterations < len(order) + 1
        else:
            run_batched = None

        ok = code == "200" and status == "workflow_completed" and order == EXPECTED_ORDER
        clean += ok
        incomplete += status != "workflow_completed"
        if run_batched is not None:
            decided += 1
            batched += run_batched
        widest_turn = max(widest_turn, max_calls)
        turns_parsed += turns
        rows.append((n, code, status, order, turns, iterations, max_calls, run_batched, ok))

    # The widest turn needs the per-turn records, so only the messages shape can give
    # it. No turn parsed in any run means those records were not there, not that the
    # model never batched.
    measured_widest = turns_parsed > 0

    print(f"{'run':>3} {'http':>4} {'status':<20} {'tools':<8} {'turns':>5} "
          f"{'max/turn':>8} {'batched':>7}  ok")
    for n, code, status, order, turns, iterations, max_calls, run_batched, ok in rows:
        # Per row, not per probe: a run whose body carried no per-turn records has no
        # widest turn, even when another run in the same folder did.
        shown_widest = str(max_calls) if turns else "-"
        # `iterations` is a turn count too, so it fills the same column when there are
        # no messages to walk. A dash means neither was there.
        turn_count = turns or iterations
        shown_turns = "-" if turn_count is None else str(turn_count)
        shown_batched = "-" if run_batched is None else ("yes" if run_batched else "no")
        print(f"{n:>3} {code:>4} {status:<20} {order:<8} {shown_turns:>5} "
              f"{shown_widest:>8} {shown_batched:>7}  {'yes' if ok else 'NO'}")

    print()
    print(TURNS_LEGEND)

    print()
    print(f"clean runs (three tools, once each, in order, workflow_completed): {clean}/{runs}")
    print(f"runs that did not complete: {incomplete}/{runs}")
    if decided:
        print(f"runs where one model turn asked for more than one tool: {batched}/{decided}")
        # The denominator is the runs this shape could decide, not the runs made. They
        # are the same number unless a run answered in a shape the others did not.
        if decided != runs:
            print(f"  (out of {decided} of the {runs} runs; the rest answered in a "
                  "shape with no turn count)")
    else:
        print(f"runs where one model turn asked for more than one tool: {NOT_MEASURED}")
    if measured_widest:
        print(f"largest number of tool calls in a single turn: {widest_turn}")
    else:
        print("largest number of tool calls in a single turn: "
              f"{NOT_MEASURED_WIDEST if decided else NOT_MEASURED}")
    return 0 if clean == runs else 1


if __name__ == "__main__":
    sys.exit(main())
