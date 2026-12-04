#!/usr/bin/env bash
# Smoke test for demo 2: the damage-control agent survives a crash mid-run.
#
#   bash tests/durable-agents/smoke-demo2.sh <crewai|langgraph|strands>
#
# This is the test the whole track exists for. It posts one fault report with a
# self-kill armed, lets the app die four seconds into the ten-second tool, starts
# it again against the same Diagrid project, and then counts tool lines across the
# two run logs:
#
#   TOOL 1 read_sensor_log      1 in total  -- replayed from history, never re-run
#   TOOL 2 check_power_routing  2 in total  -- the interrupted activity ran again
#   TOOL 3 order_repair         1 in total  -- ran for the first time after the restart
#
# That one line of arithmetic is the claim: completed work is not repeated, the
# interrupted work is, and nothing is lost. It is asserted, not described.
#
# Needs OPENAI_API_KEY and a Diagrid login; exits 75 with a SKIP line when either is
# missing, or when the framework's demo folder does not exist yet. The project is
# deleted on every exit path, including Ctrl+C.

source "$(dirname "$0")/lib.sh" || { echo "FAIL: lib.sh not found" >&2; exit 1; }
source "$(dirname "$0")/demo-lib.sh" || { echo "FAIL: demo-lib.sh not found" >&2; exit 1; }

FRAMEWORK="${1:-}"
case "$FRAMEWORK" in
  crewai|langgraph|strands) ;;
  *) echo "usage: smoke-demo2.sh <crewai|langgraph|strands>" >&2; exit 2 ;;
esac

DEMO="$ROOT/durable-agents/$FRAMEWORK/demo2-crash-recovery"
APP="$DEMO/damage-control"
PORT=5601
AGENT=damage-control
RUN_FILE=dev-crash-recovery.yaml
# Two logs, because the lesson is a crash: the first process writes one and dies,
# the second writes the other. The assertions are sums over both.
LOG_BEFORE="$DEMO/.diagrid/smoke-run-before.log"
LOG_AFTER="$DEMO/.diagrid/smoke-run-after.log"

# Before anything that costs: a framework whose demo has not been written yet is a
# SKIP, not a run that creates a Diagrid project and then fails waiting for an app
# that was never going to start.
[ -d "$DEMO" ] || skip "no $FRAMEWORK demo 2 in the repo yet"

# The fault report the README and the Instruqt page use, under a run ID the learner
# types twice: once to start the run, once after the restart to collect its answer.
RUN_ID="fault-4471"
PROMPT="Hull plating alarm on deck 7"
FAULT_ID="deck7-plating"
# Four seconds into check_power_routing's ten. The app arms this on itself, so the
# crash lands inside that tool rather than wherever a sleep in this script would put
# it. Both numbers are asserted below by the counts they produce.
KILL_AFTER=4

# Seconds to wait for `diagrid dev run` to provision the app connection, install the
# demo's dependencies and start uvicorn. The first run of a framework does a cold
# `uv sync`, which is the slow part.
BOOT_TIMEOUT=300
# Seconds for the first, crashing call. It blocks through two model turns, the first
# tool and four seconds of the second before the connection dies.
RUN_TIMEOUT=180
# Seconds for the resumed run to reach TOOL 3 after the app is back. The scheduler has
# to notice the new worker, then the interrupted tool sleeps its full ten seconds again.
RESUME_TIMEOUT=240

# post_crash_run <port> <body> <out-file> <timeout>
# Posts to /crash/run and prints the HTTP status. demo-lib.sh's post_agent_run cannot
# stand in: it posts {"task": ...} to /agent/run, and this demo's route and body are
# different ones on purpose (it is the only demo that does not use runner.serve()).
#
# The retry rule is the opposite way round from post_agent_run's. Only a 500 is
# retried -- uvicorn answers on the port a moment before the workflow runtime will
# accept a new instance, and a run posted into that window comes back 500 with
# "failed to create workflow instance: context canceled". A 000 is never retried: on
# the armed call it is the crash itself, and the process a retry would reach is gone.
post_crash_run() {
  local port="$1" body="$2" out="$3" timeout="$4" code giveup
  giveup=$(( $(date +%s) + RETRY_DEADLINE ))
  while :; do
    code="$(curl -s -o "$out" -w '%{http_code}' --max-time "$timeout" \
      -H 'Content-Type: application/json' \
      -d "$body" \
      "http://localhost:$port/crash/run")" || code=000
    [ "$code" = 500 ] || break
    [ "$(date +%s)" -ge "$giveup" ] && break
    sleep 5
  done
  printf '%s' "$code"
}

# Waits until nothing listens on <port> any more. This is the "the process is gone"
# check, and it is a real check rather than a reading of the curl status: a dead
# connection and a connection that was never open both look like 000 to curl, so the
# closed port is what tells the crash apart from an app that never came up.
wait_for_port_free() {
  local port="$1" secs="$2" i=0
  while [ "$i" -lt "$secs" ] && port_in_use "$port"; do
    sleep 1
    i=$((i + 1))
  done
  if port_in_use "$port"; then
    return 1
  fi
  return 0
}

run_demo2() {
  diagrid agent create "$AGENT" --wait >/dev/null 2>&1 \
    || die "diagrid agent create $AGENT failed in project $DURABLE_AGENTS_PROJECT"
  echo "PASS: agent $AGENT created in project $DURABLE_AGENTS_PROJECT"

  local body out code order_id message
  local before_1 before_2 before_3 after_1 after_2 after_3

  # ---------------------------------------------------------------- the crash ----
  start_agent "$DEMO" "$RUN_FILE" "$PORT" "$LOG_BEFORE"
  wait_for_log "Uvicorn running" "$BOOT_TIMEOUT"
  echo "PASS: app is serving on port $PORT"

  out="$(mktemp)"
  body="$(printf '{"id": "%s", "prompt": "%s", "kill_after_seconds": %s}' \
    "$RUN_ID" "$PROMPT" "$KILL_AFTER")"
  code="$(post_crash_run "$PORT" "$body" "$out" "$RUN_TIMEOUT")"
  rm -f "$out"
  [ "$code" = 000 ] || die "POST /crash/run answered $code; an armed run must die before it can answer"
  echo "PASS: POST /crash/run died mid-flight, as a crash does"

  wait_for_port_free "$PORT" 30 \
    || die "something is still listening on port $PORT: the app did not crash"
  echo "PASS: the app process is gone"

  # The first log stops in the middle: the slow tool announced itself and never
  # returned, and the third tool never started.
  before_1="$(log_count 'TOOL 1 read_sensor_log')"
  before_2="$(log_count 'TOOL 2 check_power_routing')"
  before_3="$(log_count 'TOOL 3 order_repair')"
  assert_eq 1 "$before_1" "TOOL 1 ran before the crash"
  assert_eq 1 "$before_2" "TOOL 2 was running when the app died"
  assert_eq 0 "$before_3" "TOOL 3 never ran before the crash"
  assert_eq "12" "$(tool_order)" "the run reached the slow tool and stopped there"

  stop_demo "$DEMO"

  # -------------------------------------------------------------- the restart ----
  # Same run file, same project, same workflow instance. Nothing is replayed by this
  # script: the Diagrid scheduler hands the unfinished work to the new worker.
  start_agent "$DEMO" "$RUN_FILE" "$PORT" "$LOG_AFTER"
  wait_for_log "Uvicorn running" "$BOOT_TIMEOUT"
  echo "PASS: app is serving again on port $PORT"

  wait_for_log 'TOOL 3 order_repair' "$RESUME_TIMEOUT"
  echo "PASS: the run resumed by itself and reached TOOL 3"

  after_1="$(log_count 'TOOL 1 read_sensor_log')"
  after_2="$(log_count 'TOOL 2 check_power_routing')"
  after_3="$(log_count 'TOOL 3 order_repair')"

  # The three lines the track is built on.
  #
  # TOOL 1 == 1 is not a formality, and it must never be relaxed as flakiness. The
  # model is free to ask for two tools in one turn; LangGraph would then run both in
  # one ToolNode, which is one workflow activity, and the crash inside the second
  # would take the first down with it -- so TOOL 1 would read twice here. If this
  # assertion ever fails, that is almost certainly why, and the fix is the system
  # prompt in app.py, never the number.
  assert_eq 1 "$((before_1 + after_1))" "TOOL 1 ran once in total: replayed from history, not re-run"
  assert_eq 2 "$((before_2 + after_2))" "TOOL 2 ran twice in total: the interrupted activity ran again"
  assert_eq 1 "$((before_3 + after_3))" "TOOL 3 ran once in total"
  assert_eq "23" "$(tool_order)" "the restarted process re-ran only the interrupted tool, then finished"

  # ---------------------------------------------------- collecting the answer ----
  # The crash killed the request that was waiting for the answer, so the learner asks
  # for the same ID again. No kill_after_seconds this time: this call must attach to
  # the finished run, say so, and hand back its recorded answer.
  out="$(mktemp)"
  body="$(printf '{"id": "%s", "prompt": "%s"}' "$RUN_ID" "$PROMPT")"
  code="$(post_crash_run "$PORT" "$body" "$out" "$RUN_TIMEOUT")"
  body="$(cat "$out")"
  rm -f "$out"
  [ "$code" = 200 ] || { echo "$body" >&2; die "re-posting /crash/run with an existing id answered $code"; }

  message="$(json_string message "$body")"
  case "$message" in
    *"already exists"*) echo "PASS: the second POST says the run already exists: $message" ;;
    *) echo "$body" >&2; die "re-posting /crash/run with an existing id did not say the run already exists" ;;
  esac
  # Same line carries the run's status, so a recorded answer can never be read as a
  # fresh one: it names the state the run is being reported from.
  case "$message" in
    *COMPLETED*) echo "PASS: workflow $RUN_ID reports COMPLETED" ;;
    *) echo "$body" >&2; die "workflow $RUN_ID does not report COMPLETED" ;;
  esac

  # The repair order in the answer is the one this fault derives -- asked of the
  # demo's own tools.py, so the test cannot drift from the implementation.
  # test_tools.py is what pins that value to RO-6812 in every framework.
  order_id="$(cd "$APP" && uv run python -c \
    "from tools import order_id_for; print(order_id_for('$FAULT_ID'))" 2>/dev/null \
    | tr -d '[:space:]')"
  [ -n "$order_id" ] || die "could not read order_id_for('$FAULT_ID') from $APP/tools.py"
  case "$body" in
    *"$order_id"*) echo "PASS: the answer that survived the crash carries repair order $order_id" ;;
    *) echo "$body" >&2; die "the answer does not mention repair order $order_id" ;;
  esac

  stop_demo "$DEMO"
}

require_keys
assert_ports_free "$PORT"
with_project run_demo2
