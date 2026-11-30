#!/usr/bin/env bash
# Shared helpers for the actors smoke tests. Source it from a smoke script:
#
#   source "$(dirname "$0")/lib.sh" "$@"
#
# Usage: start_demo <demo-dir> [port...] passes the demo's ports (app, Dapr HTTP and Dapr
# gRPC) so stop_demo can verify they are free afterwards and kill leftovers.
#
# On exit, pass or fail, the EXIT trap set by start_demo stops the demo and then runs
# purge.sh, which deletes the actor state and reminders the test left in Redis. That keeps
# Redis clean for the next test, since every language and demo shares the app ID `operations`.
# Smoke scripts also run purge.sh themselves before start_demo.
#
# Works with bash 3.2 (macOS) and Linux. Every helper that fails prints a message to
# stderr and exits non-zero.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

LANG_ARG="${1:-}"
case "$LANG_ARG" in
  dotnet|python|java|typescript) ;;
  *) echo "usage: $(basename "$0") dotnet|python|java|typescript" >&2; exit 2 ;;
esac

APP_URL="http://localhost:5401"

# Folder names differ per language: .NET uses PascalCase (Demo1-CargoHolds/Operations),
# Python, Java and TypeScript use kebab-case (demo1-cargo-holds/operations).

# demo_dir <N>: prints the absolute path of actors demo N for $LANG_ARG.
demo_dir() {
  local dotnet kebab
  case "$1" in
    1) dotnet=Demo1-CargoHolds;    kebab=demo1-cargo-holds ;;
    2) dotnet=Demo2-LoadingFrenzy; kebab=demo2-loading-frenzy ;;
    3) dotnet=Demo3-Quartermaster; kebab=demo3-quartermaster ;;
    4) dotnet=Demo4-LifeSupport;   kebab=demo4-life-support ;;
    *) die "unknown demo $1" ;;
  esac
  if [ "$LANG_ARG" = "dotnet" ]; then
    echo "$ROOT/actors/dotnet/$dotnet"
  else
    echo "$ROOT/actors/$LANG_ARG/$kebab"
  fi
}

# demo_ports: prints the ports a demo uses, to pass to start_demo: app HTTP, (.NET only) the
# HTTP/2 actor channel, Dapr HTTP and Dapr gRPC.
demo_ports() {
  if [ "$LANG_ARG" = "dotnet" ]; then
    echo "5401 5402 3540 50340"
  else
    echo "5401 3540 50340"
  fi
}

# app_dir <app-id>: prints the folder name of an app for $LANG_ARG. Python, Java and
# TypeScript folders are named after the app id; .NET folders after the project.
app_dir() {
  [ "$LANG_ARG" = "dotnet" ] || { echo "$1"; return 0; }
  case "$1" in
    operations) echo Operations ;;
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

# EXIT trap: stop the demo, then purge its actor state and reminders (purge.sh needs the
# demo's ports free).
finish() {
  trap - EXIT
  stop_demo
  bash "$ROOT/tests/actors/purge.sh" || echo "WARNING: purge.sh failed; run tests/actors/purge.sh by hand" >&2
}

# Kills a process and all its descendants.
kill_tree() {
  local pid="$1" child
  for child in $(pgrep -P "$pid" 2>/dev/null); do
    kill_tree "$child"
  done
  kill "$1" >/dev/null 2>&1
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
