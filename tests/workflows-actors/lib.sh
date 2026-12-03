#!/usr/bin/env bash
# Shared helpers for the workflows-actors smoke tests. Source it from a smoke script:
#
#   source "$(dirname "$0")/lib.sh" "$@"
#
# Every demo runs two apps from one `dapr run -f .`: `sensor-grid` (actors) and `engineering`
# (workflows). start_demo <demo-dir> [port...] passes the demo's ports (see demo_ports) so
# stop_demo can verify they are free afterwards and kill leftovers.
#
# Every workflow a smoke script starts with start_wf goes into WF_IDS. On exit, pass or fail,
# the EXIT trap set by start_demo cleans up those workflows and any other the Dapr CLI still
# lists while the sidecars are up (the `dapr workflow` CLI needs them), then stops the demo,
# then runs purge.sh, which deletes the actor state and reminders the test left in Redis.
# That keeps Redis clean for the next test, since every language and demo shares the app IDs
# `sensor-grid` and `engineering`. Smoke scripts also run purge.sh themselves before start_demo.
#
# Works with bash 3.2 (macOS) and Linux. Every helper that fails prints a message to
# stderr and exits non-zero.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

# Instance ID prefixes of the workflows this track starts. cleanup_all_workflows only touches
# these (plus WF_IDS): the app ID `engineering` is shared with other tracks and other terminals
# on this machine, and their workflows (for example `sweep-005`) must never be terminated.
TRACK_WF_PREFIXES="diag- rollout- repair- reading-"

LANG_ARG="${1:-}"
case "$LANG_ARG" in
  dotnet|python|java|typescript) ;;
  *) echo "usage: $(basename "$0") dotnet|python|java|typescript" >&2; exit 2 ;;
esac

SENSOR_URL="http://localhost:5601"
ENG_URL="http://localhost:5301"

# Folder names differ per language: .NET uses PascalCase (Demo1-ThingAndProcess/SensorGrid),
# Python, Java and TypeScript use kebab-case (demo1-thing-and-process/sensor-grid).

# demo_dir <N>: prints the absolute path of workflows-actors demo N for $LANG_ARG.
demo_dir() {
  local dotnet kebab
  case "$1" in
    1) dotnet=Demo1-ThingAndProcess;  kebab=demo1-thing-and-process ;;
    2) dotnet=Demo2-CrashHalfway;     kebab=demo2-crash-halfway ;;
    3) dotnet=Demo3-TelemetryFirehose; kebab=demo3-telemetry-firehose ;;
    4) dotnet=Demo4-Waiting;          kebab=demo4-waiting ;;
    5) dotnet=Demo5-BetterTogether;   kebab=demo5-better-together ;;
    *) die "unknown demo $1" ;;
  esac
  if [ "$LANG_ARG" = "dotnet" ]; then
    echo "$ROOT/workflows-actors/dotnet/$dotnet"
  else
    echo "$ROOT/workflows-actors/$LANG_ARG/$kebab"
  fi
}

# demo_ports: prints the ports a demo uses, to pass to start_demo: engineering app, Dapr HTTP
# and Dapr gRPC; sensor-grid app, (.NET only) the HTTP/2 actor channel, Dapr HTTP and Dapr gRPC.
demo_ports() {
  if [ "$LANG_ARG" = "dotnet" ]; then
    echo "5301 3530 50330 5601 5602 3560 50360"
  else
    echo "5301 3530 50330 5601 3560 50360"
  fi
}

# app_dir <app-id>: prints the folder name of an app for $LANG_ARG. Python, Java and
# TypeScript folders are named after the app id; .NET folders after the project.
app_dir() {
  [ "$LANG_ARG" = "dotnet" ] || { echo "$1"; return 0; }
  case "$1" in
    sensor-grid) echo SensorGrid ;;
    engineering) echo Engineering ;;
    *) die "unknown app $1" ;;
  esac
}

# prepare_app <app-dir>: installs dependencies where `dapr run` doesn't. Only TypeScript
# needs it (npm ci); dotnet run, uv run and mvn restore on their own.
prepare_app() {
  [ "$LANG_ARG" = "typescript" ] || return 0
  [ -d "$1" ] || die "app dir $1 does not exist"
  (cd "$1" && npm ci --no-audit --no-fund --loglevel=error >/dev/null) || die "npm ci failed in $1"
}

DEMO_DIR=""
DEMO_PID=""
DEMO_PORTS=""
WF_IDS=""
WF_ID=""

die() {
  echo "FAIL: $*" >&2
  exit 1
}

port_in_use() {
  if command -v lsof >/dev/null 2>&1; then
    lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1
  else
    nc -z localhost "$1" >/dev/null 2>&1
  fi
}

assert_ports_free() {
  local p
  for p in "$@"; do
    if port_in_use "$p"; then
      die "port $p is already in use"
    fi
  done
}

# Resolves an app dir: absolute paths stay as they are, relative ones are relative to
# the demo dir given to start_demo.
resolve_dir() {
  case "$1" in
    /*) echo "$1" ;;
    *) echo "${DEMO_DIR:-.}/$1" ;;
  esac
}

# start_demo <demo-dir> [port...]
# The optional ports are remembered so stop_demo can wait for them to close and kill
# whatever still holds them.
start_demo() {
  [ -d "$1" ] || die "demo dir $1 does not exist"
  DEMO_DIR="$(cd "$1" && pwd)"
  shift
  DEMO_PORTS="$*"
  mkdir -p "$DEMO_DIR/.dapr"
  cd "$DEMO_DIR" || die "cannot cd to $DEMO_DIR"
  dapr run -f . >"$DEMO_DIR/.dapr/smoke-run.log" 2>&1 &
  DEMO_PID=$!
  trap finish EXIT
}

# EXIT trap: clean up the test's workflows first (needs the sidecars), then stop the demo,
# then purge the actor state and reminders (purge.sh needs the demo's ports free).
finish() {
  trap - EXIT
  cleanup_all_workflows
  stop_demo
  bash "$ROOT/tests/workflows-actors/purge.sh" || echo "WARNING: purge.sh failed; run tests/workflows-actors/purge.sh by hand" >&2
}

# Kills a process and all its descendants.
kill_tree() {
  kill_tree_signal TERM "$1"
}

ports_busy() {
  local p busy=""
  for p in $DEMO_PORTS; do
    port_in_use "$p" && busy="$busy $p"
  done
  echo "${busy# }"
}

# Stops the demo and makes sure its ports are free: dapr stop, then wait up to 15 s,
# then kill the process tree and whatever still listens on the demo's ports.
# Smoke scripts also call it on its own to simulate a crash.
stop_demo() {
  local dir="${1:-$DEMO_DIR}" i=0 busy p pid
  trap - EXIT
  [ -n "$dir" ] && (cd "$dir" && dapr stop -f . >/dev/null 2>&1)
  if [ -n "$DEMO_PID" ]; then
    kill_tree "$DEMO_PID"
    wait "$DEMO_PID" >/dev/null 2>&1
    DEMO_PID=""
  fi
  while [ "$i" -lt 15 ] && [ -n "$(ports_busy)" ]; do
    sleep 1
    i=$((i + 1))
  done
  busy="$(ports_busy)"
  if [ -n "$busy" ]; then
    for p in $busy; do
      for pid in $(lsof -t -nP -iTCP:"$p" -sTCP:LISTEN 2>/dev/null); do
        kill_tree "$pid"
      done
    done
    sleep 2
    busy="$(ports_busy)"
    for p in $busy; do
      for pid in $(lsof -t -nP -iTCP:"$p" -sTCP:LISTEN 2>/dev/null); do
        kill -9 "$pid" >/dev/null 2>&1
      done
    done
    sleep 1
    busy="$(ports_busy)"
    [ -n "$busy" ] && echo "WARNING: port(s) $busy still in use after stop_demo; kill the leaked process manually" >&2
  fi
  return 0
}

demo_log_tail() {
  if [ -n "$DEMO_DIR" ] && [ -f "$DEMO_DIR/.dapr/smoke-run.log" ]; then
    echo "---- last 40 lines of $DEMO_DIR/.dapr/smoke-run.log ----" >&2
    tail -n 40 "$DEMO_DIR/.dapr/smoke-run.log" >&2
  fi
}

# Fails fast if `dapr run` dies; on any failure shows the tail of smoke-run.log.
wait_for_sidecar() {
  local port="$1" timeout="${2:-180}" i=0 status
  while [ "$i" -lt "$timeout" ]; do
    status="$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:$port/v1.0/healthz" 2>/dev/null)"
    [ "$status" = "204" ] && return 0
    if [ -n "$DEMO_PID" ] && ! kill -0 "$DEMO_PID" 2>/dev/null; then
      demo_log_tail
      die "dapr run exited before the sidecar on port $port became healthy"
    fi
    # `dapr run` stays alive when only the app fails to start, so also look for its message.
    if grep -q "The App process exited" "$DEMO_DIR/.dapr/smoke-run.log" 2>/dev/null; then
      demo_log_tail
      die "the app process exited before the sidecar on port $port became healthy"
    fi
    sleep 1
    i=$((i + 1))
  done
  demo_log_tail
  die "Dapr sidecar on port $port not healthy after ${timeout}s"
}

# wait_for_sidecars [timeout]: waits for both sidecars, engineering (3530) and sensor-grid (3560).
wait_for_sidecars() {
  wait_for_sidecar 3530 "${1:-180}"
  wait_for_sidecar 3560 "${1:-180}"
}

# Prints the newest app log (not the daprd log) of an app.
app_log() {
  local dir
  dir="$(resolve_dir "$1")"
  # shellcheck disable=SC2012
  ls -t "$dir"/.dapr/logs/"$2"_app_*.log 2>/dev/null | head -n 1
}

wait_for_log() {
  local dir="$1" app="$2" needle="$3" timeout="${4:-60}" i=0 log
  while [ "$i" -lt "$timeout" ]; do
    log="$(app_log "$dir" "$app")"
    if [ -n "$log" ] && grep -qF -- "$needle" "$log"; then
      return 0
    fi
    sleep 1
    i=$((i + 1))
  done
  die "'$needle' not found in $app log after ${timeout}s"
}

count_log() {
  local log
  log="$(app_log "$1" "$2")"
  if [ -z "$log" ]; then
    echo 0
    return 0
  fi
  grep -cF -- "$3" "$log"
  return 0
}

# assert_last_log_is_warning <app-dir> <app> <needle> <message>
# Checks the log level of the newest line containing <needle>. Each language prints the level
# its own way: Python "WARNING:<logger>:", Spring Boot " WARN ", the .NET console logger
# "warn: <category>" on the line before the message, and Node's console.warn nothing at all
# (so TypeScript is not checked).
assert_last_log_is_warning() {
  local log level
  [ "$LANG_ARG" = "typescript" ] && { echo "PASS: $4 (level not checked for typescript)"; return 0; }
  log="$(app_log "$1" "$2")"
  [ -n "$log" ] || die "$4 (no $2 log)"
  level="$(awk -v needle="$3" '
    index($0, needle) { line = $0; before = prev }
    { prev = $0 }
    END {
      if (line ~ /WARNING:/ || line ~ / WARN / || before ~ /warn: /) print "WARNING"
      else print "NOT WARNING"
    }' "$log")"
  assert_eq "WARNING" "$level" "$4"
}

# Prints "<status> <body>".
post_json() {
  local out status body
  out="$(curl -s --max-time 30 -w '\n%{http_code}' -X POST -H 'Content-Type: application/json' -d "$2" "$1")" \
    || die "POST $1 failed"
  status="$(echo "$out" | tail -n 1)"
  body="$(echo "$out" | sed '$d')"
  echo "$status $body"
}

assert_eq() {
  [ "$1" = "$2" ] || die "$3 (expected '$1', got '$2')"
  echo "PASS: $3"
}

# Prints "<status> <body>".
get_json() {
  local out status body
  out="$(curl -s --max-time 30 -w '\n%{http_code}' "$1")" || die "GET $1 failed"
  status="$(echo "$out" | tail -n 1)"
  body="$(echo "$out" | sed '$d')"
  echo "$status $body"
}

# json_field <field>: reads a JSON object on stdin and prints one field as compact JSON
# (strings without quotes). Keeps the key order of nested objects.
json_field() {
  python3 -c '
import json, sys
value = json.load(sys.stdin)[sys.argv[1]]
print(value if isinstance(value, str) else json.dumps(value, separators=(",", ":")))
' "$1"
}

# with_timeout <seconds> <command...>: runs a command and kills it if it hasn't finished in
# time (macOS has no `timeout`). Returns the command's exit code, or 1 if it was killed.
with_timeout() {
  local secs="$1" pid i=0
  shift
  "$@" >/dev/null 2>&1 &
  pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    if [ "$i" -ge "$secs" ]; then
      kill "$pid" >/dev/null 2>&1
      wait "$pid" >/dev/null 2>&1
      return 1
    fi
    sleep 1
    i=$((i + 1))
  done
  wait "$pid"
}

# start_wf <route> <idField> <json-body>: POSTs the body to the engineering app, expects 200 or
# 202, and remembers the workflow ID in WF_IDS and in WF_ID. <idField> is the response key that
# holds the ID (for example instanceId). Call it directly, not inside $(...): a subshell would
# lose WF_IDS, so read the new ID from $WF_ID afterwards.
start_wf() {
  local result status
  result="$(post_json "$ENG_URL$1" "$3")"
  status="${result%% *}"
  case "$status" in 200|202) ;; *) die "POST $1 $3 answered '$result', expected 200 or 202" ;; esac
  WF_ID="$(echo "${result#* }" | json_field "$2")"
  WF_IDS="$WF_IDS $WF_ID"
}

# wf_get <route> <id>: GET <route>/<id> on the engineering app. Prints "<status> <body>".
wf_get() {
  get_json "$ENG_URL$1/$2"
}

# wait_for_wf_status <route> <id> <STATUS> [timeout=60]: polls the status field of
# GET <route>/<id> until it is <STATUS>.
wait_for_wf_status() {
  local route="$1" id="$2" want="$3" timeout="${4:-60}" i=0 status="" result
  while [ "$i" -lt "$timeout" ]; do
    result="$(wf_get "$route" "$id")"
    if [ "${result%% *}" = "200" ]; then
      status="$(echo "${result#* }" | json_field status)"
    else
      status="HTTP ${result%% *}"
    fi
    [ "$status" = "$want" ] && { echo "PASS: $id is $want"; return 0; }
    sleep 1
    i=$((i + 1))
  done
  die "$id not $want after ${timeout}s (last status: $status)"
}

# redis_count <pattern>: prints the number of Redis keys that match the pattern, for example
# redis_count 'sensor-grid||*'.
redis_count() {
  docker exec dapr_redis sh -c "redis-cli --scan --pattern '$1' | wc -l" | tr -d ' \r\n'
  echo
}

# crash_demo: simulates a crash by sending SIGINT to the `dapr run` process tree, which is
# what Ctrl+C does, then waits for the demo's ports to close. All four languages stop
# without cleaning up their workflows and actors this way. Call start_demo again to restart.
crash_demo() {
  local i=0
  [ -n "$DEMO_PID" ] || die "crash_demo: no demo is running"
  kill_tree_signal INT "$DEMO_PID"
  while [ "$i" -lt 30 ] && { kill -0 "$DEMO_PID" 2>/dev/null || [ -n "$(ports_busy)" ]; }; do
    sleep 1
    i=$((i + 1))
  done
  if kill -0 "$DEMO_PID" 2>/dev/null; then
    die "dapr run still alive ${i}s after SIGINT"
  fi
  wait "$DEMO_PID" >/dev/null 2>&1
  DEMO_PID=""
  [ -z "$(ports_busy)" ] || die "port(s) $(ports_busy) still in use ${i}s after SIGINT"
  echo "PASS: demo crashed, ports free"
}

# kill_tree_signal <signal> <pid>: sends a signal to a process and all its descendants.
kill_tree_signal() {
  local sig="$1" pid="$2" child
  for child in $(pgrep -P "$pid" 2>/dev/null); do
    kill_tree_signal "$sig" "$child"
  done
  kill -"$sig" "$pid" >/dev/null 2>&1
}

# cli_status <id>: the runtime status the Dapr CLI reports, empty if the workflow is unknown.
# (`dapr workflow list` can't combine a status filter with `-o ids`, so read the JSON.)
cli_status() {
  dapr workflow list -a engineering -o json 2>/dev/null | python3 -c '
import json, sys
try:
    rows = json.load(sys.stdin)
except ValueError:
    rows = []
print(next((r["runtimeStatus"] for r in rows if r["instanceID"] == sys.argv[1]), ""))
' "$1"
}

# cleanup_workflow <id>: removes the workflow from the state store. Uses the Dapr CLI, which talks
# to the running sidecar. A running or suspended workflow is terminated first, then purged. A
# PENDING workflow (scheduled, never started) can hang a terminate, so it is force-purged. A
# finished workflow is never terminated: Dapr 1.19.1 stalled a finished workflow that received a
# control call (fixed in 1.19.2), and a stalled instance can only be purged with --force.
cleanup_workflow() {
  local id="$1" i=0
  case "$(cli_status "$id")" in
    "") return 0 ;;
    PENDING)
      with_timeout 15 dapr workflow purge "$id" --force -a engineering \
        || echo "WARNING: could not purge $id; run: dapr workflow purge $id --force -a engineering" >&2
      return 0
      ;;
    RUNNING|SUSPENDED)
      with_timeout 15 dapr workflow terminate "$id" -a engineering
      # Terminate is asynchronous; purge only works once the workflow is TERMINATED.
      while [ "$i" -lt 15 ] && [ "$(cli_status "$id")" != "TERMINATED" ]; do
        sleep 1
        i=$((i + 1))
      done
      ;;
  esac
  with_timeout 15 dapr workflow purge "$id" -a engineering \
    || echo "WARNING: could not purge $id; run: dapr workflow purge $id --force -a engineering" >&2
  return 0
}

# filter_track_ids: reads IDs from the arguments and prints those that start with one of
# TRACK_WF_PREFIXES, space separated. Everything else is skipped.
filter_track_ids() {
  local id p out=""
  for id in "$@"; do
    for p in $TRACK_WF_PREFIXES; do
      case "$id" in
        "$p"*) out="$out $id"; break ;;
      esac
    done
  done
  echo "${out# }"
}

# cleanup_all_workflows: cleans up every ID in WF_IDS and every workflow the Dapr CLI still
# lists for engineering whose ID starts with a TRACK_WF_PREFIXES prefix. Needs the sidecar, so it
# does nothing when the engineering sidecar is down. The EXIT trap calls it, and smoke tests call
# it while the apps still run to check that nothing is left.
cleanup_all_workflows() {
  local id listed
  port_in_use 3530 || { WF_IDS=""; return 0; }
  listed="$(dapr workflow list -a engineering -o json 2>/dev/null | python3 -c '
import json, sys
try:
    rows = json.load(sys.stdin)
except ValueError:
    rows = []
print(" ".join(r["instanceID"] for r in rows))
')"
  listed="$(filter_track_ids $listed)"
  for id in $WF_IDS $listed; do
    cleanup_workflow "$id"
  done
  WF_IDS=""
}
