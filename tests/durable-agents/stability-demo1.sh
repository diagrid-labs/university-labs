#!/usr/bin/env bash
# How stable is the tool sequence? Spec risk 9, measured rather than assumed.
#
#   bash tests/durable-agents/stability-demo1.sh <crewai|langgraph|strands> [runs]
#
# Posts the same fault report N times (20 by default) to one running demo and counts
# the runs where the three tools ran exactly once each, in order. The answer belongs
# in the framework's task report as a fraction: 20/20, 18/20, whatever it is. Below
# 20, the fix is the system prompt in app.py, never the assertion.
#
# It also reports whether the model ever asked for more than one tool in a single
# turn. That matters for LangGraph: ToolNode is one graph node, so a turn with two
# tool calls becomes one activity and both tools replay after a crash -- which would
# break demo 2's "TOOL 1 once, TOOL 2 twice" lesson.
#
# NOT part of run-all.sh: twenty live agent runs cost real money and about seven
# minutes. Run it by hand when a framework's demo 1 lands, and record the fraction.
#
# One project, one `diagrid dev run` and N sequential posts, rather than N smoke
# runs: twenty project create/delete cycles would cost more than the runs do.

source "$(dirname "$0")/lib.sh" || { echo "FAIL: lib.sh not found" >&2; exit 1; }
source "$(dirname "$0")/demo-lib.sh" || { echo "FAIL: demo-lib.sh not found" >&2; exit 1; }

# Absolute: start_agent cds into the demo folder, so a relative path would write
# the run log somewhere else and the wait for the readiness line would never match.
DIR="$(cd "$(dirname "$0")" && pwd)"

FRAMEWORK="${1:-}"
RUNS="${2:-20}"
case "$FRAMEWORK" in
  crewai|langgraph|strands) ;;
  *) echo "usage: stability-demo1.sh <crewai|langgraph|strands> [runs]" >&2; exit 2 ;;
esac
case "$RUNS" in
  ''|*[!0-9]*) echo "usage: stability-demo1.sh <framework> [runs]" >&2; exit 2 ;;
esac
# Every run is a paid call to the model, so the count is bounded at both ends.
# Zero would report 0/0, where clean == runs, and exit 0: a pass that measured
# nothing is the worst thing this script could print.
[ "$RUNS" -ge 1 ] || { echo "runs must be at least 1; 0 runs would report 0/0 and exit 0" >&2; exit 2; }
MAX_RUNS="${STABILITY_MAX_RUNS:-50}"
# A cost guard that fails open is not a cost guard: a non-numeric override would make
# `[ -gt ]` error, `if` read that as false, and the cap vanish. Fall back to 50.
case "$MAX_RUNS" in
  ''|*[!0-9]*|0)
    echo "STABILITY_MAX_RUNS must be a positive whole number, got '$MAX_RUNS'; using 50" >&2
    MAX_RUNS=50 ;;
esac
if [ "$RUNS" -gt "$MAX_RUNS" ]; then
  echo "refusing $RUNS runs: the cap is $MAX_RUNS. Twenty is the number the spec asks for." >&2
  echo "Raise it deliberately with STABILITY_MAX_RUNS=$RUNS if you really mean it." >&2
  exit 2
fi

DEMO="$ROOT/durable-agents/$FRAMEWORK/demo1-damage-control"
PORT=5601
AGENT=damage-control
RUN_FILE=dev-damage-control.yaml
TASK="Hull plating alarm on deck 7"
BOOT_TIMEOUT=300
RUN_TIMEOUT=180

# Where the per-run answers and the run log are kept, so the fraction can be
# re-derived from the evidence rather than taken on trust. Git-ignored.
OUT="$DIR/.stability/$FRAMEWORK"
LOG="$OUT/run.log"

[ -d "$DEMO" ] || skip "no $FRAMEWORK demo 1 in the repo yet"

# What this measurement was taken against, saved next to the answers. Without it a
# fraction from another framework, or from next month, cannot be compared with this one
# from the evidence alone. The commit pins the whole app, system prompt included -- but
# only when the tree is clean, so an unclean one is marked rather than quietly pinned to
# a commit that does not contain what ran. The model and temperature lines are a
# convenience read out of the demo's app.py, and say "unknown" rather than guess.
#
# The temperature line is labelled "declared" and the label is load-bearing. All this
# function can see is what the source asks for. Whether the framework's runner forwards
# that to the model is the runner's business and is not visible from here -- measured on
# diagrid 0.5.5: LangGraph passes it straight to ChatOpenAI and Strands merges it into
# the OpenAI request body itself, while CrewAI's call_llm_activity calls litellm with the
# model name, the messages and the tool definitions and nothing else, so a CrewAI run
# declaring 0 is not a run at 0. A file that said plain "temperature: 0" would be stating,
# as measured evidence, a fact about the model call that nobody measured for one of the
# three. Hence the name, and the note under it.
write_context() {
  local app="$DEMO/damage-control/app.py" model temperature commit
  model="$(sed -n 's/^MODEL *= *"\(.*\)"/\1/p' "$app" 2>/dev/null | head -n 1)"
  # Comments stripped before the search, so a sentence *about* temperature cannot supply
  # the value. CrewAI's app.py carries a comment explaining why its declared temperature
  # does not reach the model, and that comment contains the string this looks for.
  #
  # Both spellings, because the three demos write it two ways: `temperature=0` as a
  # keyword argument (LangGraph, CrewAI) and `"temperature": 0` inside the params dict
  # Strands hands its model object. Matching only the first recorded "unknown" for
  # Strands -- a blank where there is a real, and in that framework actually applied,
  # value.
  temperature="$(sed 's/#.*//' "$app" 2>/dev/null \
    | sed -n 's/.*temperature"\{0,1\}[:=][[:space:]]*\([0-9.][0-9.]*\).*/\1/p' | head -n 1)"
  commit="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
  [ -z "$(git -C "$ROOT" status --porcelain 2>/dev/null)" ] || commit="$commit (dirty)"
  {
    echo "framework:              $FRAMEWORK"
    echo "runs:                   $RUNS"
    echo "task:                   $TASK"
    echo "model:                  ${model:-unknown}"
    echo "temperature (declared): ${temperature:-unknown}"
    echo "commit:                 $commit"
    echo "taken:                  $(date -u '+%Y-%m-%d %H:%M:%SZ')"
    echo "note:                   temperature is read out of app.py's source. It is what"
    echo "                        the demo asks for, not evidence of what reached the model."
  } >"$OUT/context.txt"
}

probe() {
  diagrid agent create "$AGENT" --wait >/dev/null 2>&1 \
    || die "diagrid agent create $AGENT failed in project $DURABLE_AGENTS_PROJECT"

  # Clear the previous probe's answers by name, so a stale run-7.json can never be
  # read as part of this measurement.
  mkdir -p "$OUT"
  rm -f "$OUT"/run-*.json "$OUT"/order-*.txt "$OUT"/code-*.txt "$OUT/context.txt" "$LOG"
  write_context
  start_agent "$DEMO" "$RUN_FILE" "$PORT" "$LOG"
  wait_for_log "$READY_LINE" "$BOOT_TIMEOUT"
  echo "app is up; running $RUNS agent runs"

  local n=1 before code
  while [ "$n" -le "$RUNS" ]; do
    # Remember where the log stood, so this run's TOOL lines can be told from the
    # ones before it. The runs are sequential: POST /agent/run blocks until the
    # workflow ends, so the slice between two marks is exactly one run.
    before="$(( $(wc -l <"$LOG") + 1 ))"
    code="$(post_agent_run "$PORT" "$TASK" "$OUT/run-$n.json" "$RUN_TIMEOUT")"
    echo "$code" >"$OUT/code-$n.txt"
    tool_order "$before" >"$OUT/order-$n.txt"
    echo "run $n: http=$code tools=$(cat "$OUT/order-$n.txt")"
    n=$((n + 1))
  done

  stop_demo "$DEMO"
}

require_keys
assert_ports_free "$PORT"
RC=0
with_project probe || RC=$?
# No summary over a probe that did not finish: a table of zeros next to a FAIL reads
# like a measurement, and it is not one.
[ "$RC" = 0 ] || exit "$RC"

echo
# The summary reads the saved answers, so it can be re-run without re-running the
# agent: `uv run python stability_report.py .stability/<framework> <runs>`.
(cd "$DIR" && uv run python stability_report.py ".stability/$FRAMEWORK" "$RUNS")
