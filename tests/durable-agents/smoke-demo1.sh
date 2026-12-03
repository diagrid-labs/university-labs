#!/usr/bin/env bash
# Smoke test for demo 1: the damage-control agent answers a fault report.
#
#   bash tests/durable-agents/smoke-demo1.sh <crewai|langgraph|strands>
#
# Creates a throwaway Diagrid project, registers the `damage-control` agent in it,
# starts the demo with `diagrid dev run`, posts one fault report and checks the
# structure of what comes back: the three tools ran once each, the repair order in
# the answer is the one the fault derives, and the workflow instance completed.
# It never asserts on the model's prose -- that changes from run to run and saying
# nothing about it is the point.
#
# Needs OPENAI_API_KEY and a Diagrid login; exits 75 with a SKIP line when either
# is missing. The project is deleted on every exit path, including Ctrl+C.

source "$(dirname "$0")/lib.sh" || { echo "FAIL: lib.sh not found" >&2; exit 1; }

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

# The fault report the README and the Instruqt page use.
TASK="Hull plating alarm on deck 7"
FAULT_ID="deck7-plating"

# Seconds to wait for `diagrid dev run` to provision the app connection, install
# the demo's dependencies and start uvicorn. The first run of a framework does a
# cold `uv sync`, which is the slow part.
BOOT_TIMEOUT=300
# Seconds for one agent run. Three tool calls with a 10 s sleep in the middle,
# plus the model's turns.
RUN_TIMEOUT=180

LOG=""

# Starts `diagrid dev run` in the background and arranges for stop_demo to stop it.
# This mirrors lib.sh's start_demo, which starts `dapr run` instead: these demos run
# against Diagrid, not a local sidecar. stop_demo itself is reused as it is.
start_agent() {
  DEMO_DIR="$DEMO"
  DEMO_PORTS="$PORT"
  LOG="$DEMO/.diagrid/smoke-run.log"
  mkdir -p "$DEMO/.diagrid"
  : >"$LOG"
  cd "$DEMO" || die "cannot cd to $DEMO"
  # `uv run` so the CLI runs with the demo's toolchain, as the README tells the
  # learner to start it. The run file's own command re-enters uv in the app folder.
  uv run diagrid dev run -f "$RUN_FILE" --approve >"$LOG" 2>&1 &
  DEMO_PID=$!
  trap "stop_demo '$DEMO'" EXIT
}

# Waits until <pattern> shows up in the run log, or gives up after <seconds>.
wait_for_log() {
  local pattern="$1" secs="$2" i=0
  while [ "$i" -lt "$secs" ]; do
    grep -q "$pattern" "$LOG" 2>/dev/null && return 0
    kill -0 "$DEMO_PID" 2>/dev/null || break
    sleep 1
    i=$((i + 1))
  done
  echo "---- last 40 lines of $LOG ----" >&2
  tail -n 40 "$LOG" >&2
  die "'$pattern' did not appear in the run log within ${secs}s"
}

# How many times <pattern> appears in the run log.
log_count() {
  grep -c "$1" "$LOG" 2>/dev/null | tr -d '[:space:]'
}

# The JSON string value of <key> in <json>. The runner answers one line of JSON.
json_string() {
  printf '%s' "$2" | sed -n "s/.*\"$1\"[[:space:]]*:[[:space:]]*\"\([^\"]*\)\".*/\1/p" | head -n 1
}

# Posts the fault report and prints the answer.
# Uvicorn answers on the port a moment before the workflow runtime will accept a
# new instance, and a run posted into that window comes back 500 with
# "failed to create workflow instance: context canceled". So a non-200 is retried
# for up to a minute; a 200 is the answer, whether the run succeeded or failed,
# and is never retried -- each retry would be another call to OpenAI.
post_agent_run() {
  local out code i=0
  out="$(mktemp)"
  while [ "$i" -lt 12 ]; do
    code="$(curl -s -o "$out" -w '%{http_code}' --max-time "$RUN_TIMEOUT" \
      -H 'Content-Type: application/json' \
      -d "{\"task\": \"$TASK\"}" \
      "http://localhost:$PORT/agent/run")" || code=000
    if [ "$code" = 200 ]; then
      cat "$out"
      rm -f "$out"
      return 0
    fi
    i=$((i + 1))
    sleep 5
  done
  cat "$out" >&2
  rm -f "$out"
  die "POST /agent/run kept answering $code; the workflow runtime never accepted the run"
}

run_demo1() {
  # The agent has to exist in the project before the app may connect as it. No
  # --deploy-managed-kv and no --deploy-managed-pubsub anywhere: the managed
  # workflow store comes with the project and is all this track uses.
  diagrid agent create "$AGENT" --wait >/dev/null 2>&1 \
    || die "diagrid agent create $AGENT failed in project $DURABLE_AGENTS_PROJECT"
  echo "PASS: agent $AGENT created in project $DURABLE_AGENTS_PROJECT"

  start_agent
  wait_for_log "Uvicorn running" "$BOOT_TIMEOUT"
  echo "PASS: app is serving on port $PORT"

  local body status_body instance_id
  body="$(post_agent_run)"
  # A run that failed answers 200 with the error in the body, so say so here
  # rather than letting the tool counts below report it as a missing log line.
  case "$body" in
    *'"workflow_completed"'*) ;;
    *) echo "$body" >&2; die "the agent run did not complete" ;;
  esac

  # Structure, not prose: each tool logged itself exactly once.
  assert_eq 1 "$(log_count 'TOOL 1 read_sensor_log')" "TOOL 1 ran once"
  assert_eq 1 "$(log_count 'TOOL 2 check_power_routing')" "TOOL 2 ran once"
  assert_eq 1 "$(log_count 'TOOL 3 order_repair')" "TOOL 3 ran once"

  # The repair order in the answer is the one this fault derives -- asked of the
  # demo's own tools.py, so the test cannot drift from the implementation.
  local order_id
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
