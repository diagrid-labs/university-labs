#!/usr/bin/env bash
# Smoke test for demo 1: the damage-control agent answers a fault report.
#
#   bash tests/durable-agents/smoke-demo1.sh <crewai|langgraph|strands>
#
# Creates a throwaway Diagrid project, registers the `damage-control` agent in it,
# starts the demo with `diagrid dev run`, posts one fault report and checks the
# structure of what comes back: the three tools ran once each and in order, the
# repair order in the answer is the one the fault derives, and the workflow instance
# completed. It never asserts on the model's prose -- that changes from run to run
# and saying nothing about it is the point.
#
# Needs OPENAI_API_KEY and a Diagrid login; exits 75 with a SKIP line when either is
# missing, or when the framework's demo folder does not exist yet. The project is
# deleted on every exit path, including Ctrl+C.

source "$(dirname "$0")/lib.sh" || { echo "FAIL: lib.sh not found" >&2; exit 1; }
source "$(dirname "$0")/demo-lib.sh" || { echo "FAIL: demo-lib.sh not found" >&2; exit 1; }

FRAMEWORK="${1:-}"
case "$FRAMEWORK" in
  crewai|langgraph|strands) ;;
  *) echo "usage: smoke-demo1.sh <crewai|langgraph|strands>" >&2; exit 2 ;;
esac

DEMO="$ROOT/durable-agents/$FRAMEWORK/demo1-damage-control"
APP="$DEMO/damage-control"
PORT=5601
AGENT=damage-control
RUN_FILE=dev-damage-control.yaml
LOG="$DEMO/.diagrid/smoke-run.log"

# Before anything that costs: a framework whose demo has not been written yet is a
# SKIP, not a run that creates a Diagrid project and then fails waiting for an app
# that was never going to start.
[ -d "$DEMO" ] || skip "no $FRAMEWORK demo 1 in the repo yet"

# The fault report the README and the Instruqt page use.
TASK="Hull plating alarm on deck 7"
FAULT_ID="deck7-plating"

# Seconds to wait for `diagrid dev run` to provision the app connection, install the
# demo's dependencies and start uvicorn. The first run of a framework does a cold
# `uv sync`, which is the slow part.
BOOT_TIMEOUT=300
# Seconds for one agent run. Three tool calls with a 10 s sleep in the middle, plus
# the model's turns.
RUN_TIMEOUT=180

run_demo1() {
  # The agent has to exist in the project before the app may connect as it. No
  # --deploy-managed-kv and no --deploy-managed-pubsub anywhere: the managed
  # workflow store comes with the project and is all this track uses.
  diagrid agent create "$AGENT" --wait >/dev/null 2>&1 \
    || die "diagrid agent create $AGENT failed in project $DURABLE_AGENTS_PROJECT"
  echo "PASS: agent $AGENT created in project $DURABLE_AGENTS_PROJECT"

  start_agent "$DEMO" "$RUN_FILE" "$PORT" "$LOG"
  wait_for_log "Uvicorn running" "$BOOT_TIMEOUT"
  echo "PASS: app is serving on port $PORT"

  local body out code status_body instance_id order_id
  out="$(mktemp)"
  code="$(post_agent_run "$PORT" "$TASK" "$out" "$RUN_TIMEOUT")"
  body="$(cat "$out")"
  rm -f "$out"
  [ "$code" = 200 ] || { echo "$body" >&2; die "POST /agent/run answered $code"; }
  # A run that failed answers 200 with the error in the body, so say so here rather
  # than letting the tool assertions below report it as a missing log line.
  case "$body" in
    *'"workflow_completed"'*) ;;
    *) echo "$body" >&2; die "the agent run did not complete" ;;
  esac

  # Structure, not prose: each tool logged itself exactly once, and in the order the
  # story tells. Counting alone would pass on any permutation.
  assert_eq 1 "$(log_count 'TOOL 1 read_sensor_log')" "TOOL 1 ran once"
  assert_eq 1 "$(log_count 'TOOL 2 check_power_routing')" "TOOL 2 ran once"
  assert_eq 1 "$(log_count 'TOOL 3 order_repair')" "TOOL 3 ran once"
  assert_eq "123" "$(tool_order)" "the tools ran in order"

  # The repair order in the answer is the one this fault derives -- asked of the
  # demo's own tools.py, so the test cannot drift from the implementation.
  # test_tools.py is what pins that value to RO-6812 in every framework.
  order_id="$(cd "$APP" && uv run python -c \
    "from tools import order_id_for; print(order_id_for('$FAULT_ID'))" 2>/dev/null \
    | tr -d '[:space:]')"
  [ -n "$order_id" ] || die "could not read order_id_for('$FAULT_ID') from $APP/tools.py"
  case "$body" in
    *"$order_id"*) echo "PASS: the answer carries repair order $order_id" ;;
    *) echo "$body" >&2; die "the answer does not mention repair order $order_id" ;;
  esac

  # The same run, asked for by instance ID, reports COMPLETED.
  instance_id="$(json_string instance_id "$body")"
  [ -n "$instance_id" ] || { echo "$body" >&2; die "no instance_id in the answer"; }
  status_body="$(curl -s --max-time 30 "http://localhost:$PORT/agent/run/$instance_id")"
  # The runner reports the Dapr enum, so the value reads "WorkflowStatus.COMPLETED".
  case "$(json_string status "$status_body")" in
    *COMPLETED) echo "PASS: GET /agent/run/$instance_id reports COMPLETED" ;;
    *) echo "$status_body" >&2; die "GET /agent/run/$instance_id does not report COMPLETED" ;;
  esac

  stop_demo "$DEMO"
}

require_keys
assert_ports_free "$PORT"
with_project run_demo1
