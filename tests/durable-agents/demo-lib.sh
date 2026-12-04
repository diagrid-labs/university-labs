#!/usr/bin/env bash
# Helpers shared by the durable-agents demo scripts. Source it after lib.sh:
#
#   source "$(dirname "$0")/lib.sh"
#   source "$(dirname "$0")/demo-lib.sh"
#
# lib.sh (the harness) owns the Diagrid project, the process tree and the ports.
# This file owns what is specific to these demos: starting one with
# `diagrid dev run`, reading its console log, and driving POST /agent/run.
#
# smoke-demo1.sh and stability-demo1.sh both use it, so the smoke test and the
# stability probe read the tool sequence the same way rather than two similar ways.

# Path of the log the running demo writes to. Set by start_agent.
AGENT_LOG=""

# The line the demo prints when its workflow backend will really accept a run, and the
# only line worth waiting for before posting. "Uvicorn running" is earlier and means
# less: the port answers before the backend accepts creates, and a run posted into that
# gap comes back 500 "failed to create workflow instance: context canceled".
# Every demo app prints exactly this text. See announce_when_ready in its app.py.
READY_LINE="READY: damage-control accepts runs"

# start_agent <demo-dir> <run-file> <port> <log-file>
# Starts `diagrid dev run` in the background and arranges for lib.sh's stop_demo to
# stop it. This mirrors lib.sh's start_demo, which starts `dapr run` instead: these
# demos run against Diagrid, not a local sidecar. stop_demo is reused as it is.
start_agent() {
  local demo_dir="$1" run_file="$2" port="$3" log="$4"
  [ -d "$demo_dir" ] || die "demo dir $demo_dir does not exist"
  # This function cds into the demo folder, so a relative log path would be written
  # somewhere other than where the caller then waits and reads. That failure surfaces
  # as "'READY: ...' did not appear in the run log within 300s", which points
  # nowhere near the cause; say it now instead.
  case "$log" in
    /*|[A-Za-z]:[/\\]*) ;;
    *) die "start_agent needs an absolute log path, got '$log'" ;;
  esac
  DEMO_DIR="$demo_dir"
  DEMO_PORTS="$port"
  AGENT_LOG="$log"
  mkdir -p "$(dirname "$log")"
  : >"$log"
  cd "$demo_dir" || die "cannot cd to $demo_dir"
  # The README's command is a plain `diagrid dev run -f <file> --approve`, and that is
  # what was verified by hand against all three frameworks. The `uv run` in front here is
  # the form these scripts have always used and every smoke run has passed on; it reaches
  # the same CLI, because the Diagrid CLI is not one of the demo's dependencies and there
  # is no uv project in the demo folder to put it in. Either form works. Don't read this
  # line as the one to copy -- the README's is.
  uv run diagrid dev run -f "$run_file" --approve >"$log" 2>&1 &
  DEMO_PID=$!
  trap "stop_demo '$demo_dir'" EXIT
}

# wait_for_log <pattern> <seconds>
# Waits until <pattern> shows up in the run log, or gives up.
wait_for_log() {
  local pattern="$1" secs="$2" i=0
  while [ "$i" -lt "$secs" ]; do
    grep -q "$pattern" "$AGENT_LOG" 2>/dev/null && return 0
    kill -0 "$DEMO_PID" 2>/dev/null || break
    sleep 1
    i=$((i + 1))
  done
  echo "---- last 40 lines of $AGENT_LOG ----" >&2
  tail -n 40 "$AGENT_LOG" >&2
  die "'$pattern' did not appear in the run log within ${secs}s"
}

# log_count <pattern> -- how many lines of the run log match.
log_count() {
  grep -c "$1" "$AGENT_LOG" 2>/dev/null | tr -d '[:space:]'
}

# tool_order [from-line] -- the TOOL numbers in the order they were logged, as one
# string: three tools in the documented order read "123". Counting the lines is not
# enough, because one of each is compatible with any permutation, and demo 2's whole
# lesson is about which tool replays.
# With a line number, only the part of the log after it is read, which is how the
# stability probe gets one run's sequence rather than every run's.
tool_order() {
  local from="${1:-1}"
  sed -n "${from},\$p" "$AGENT_LOG" | grep -o 'TOOL [0-9]' | tr -d 'TOL ' | tr -d '\n'
}

# json_string <key> <json> -- the string value of <key>. The runner answers one line.
json_string() {
  printf '%s' "$2" | sed -n "s/.*\"$1\"[[:space:]]*:[[:space:]]*\"\([^\"]*\)\".*/\1/p" | head -n 1
}

# post_agent_run <port> <task> <out-file> <run-timeout>
# Posts a fault report and leaves the body in <out-file>. Prints the HTTP status.
# One call, no retry. There used to be a retry loop here for exactly one reason: the
# startup race, which the caller now waits out by waiting for READY_LINE instead of
# "Uvicorn running". Retrying past a 500 would hide the race coming back, and a learner
# posting by hand gets no retry either -- so if this fails, the demo failed.
post_agent_run() {
  local port="$1" task="$2" out="$3" run_timeout="$4" code
  code="$(curl -s -o "$out" -w '%{http_code}' --max-time "$run_timeout" \
    -H 'Content-Type: application/json' \
    -d "{\"task\": \"$task\"}" \
    "http://localhost:$port/agent/run")" || code=000
  printf '%s' "$code"
}
