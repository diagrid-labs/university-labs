#!/usr/bin/env bash
# Shared helpers for the durable-agents smoke tests. Source it from a smoke script:
#
#   source "$(dirname "$0")/lib.sh"
#
# The demos call OpenAI and run against a Diagrid project, so every smoke script starts
# with require_keys (skips when it cannot run) and runs its body through with_project,
# which creates a throwaway project and always deletes it again.
#
# The track's app listens on port 5601 and one demo runs at a time.
#
# Works with bash 3.2 (macOS), Git Bash on Windows and Linux. Every helper that fails
# prints a message to stderr and exits non-zero.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

DEMO_DIR=""
DEMO_PID=""
DEMO_PORTS=""

# Name of the project this run created. Empty when there is none (or it is deleted).
DURABLE_AGENTS_PROJECT=""

# The project that was the default before --use replaced it; put back after the delete.
PREVIOUS_PROJECT=""

die() {
  echo "FAIL: $*" >&2
  exit 1
}

# Exits 0 with a SKIP message when the environment cannot run the demos, so run-all.sh
# passes on a fork's pull request. Two independent checks:
#   OpenAI:  OPENAI_API_KEY must be set.
#   Diagrid: DIAGRID_API_KEY is set (CI), or `diagrid whoami` succeeds (a developer who
#            has run `diagrid login`). The key is logged in first; an existing login is
#            used as it is.
# The keys never reach stdout.
require_keys() {
  if [ -z "${OPENAI_API_KEY:-}" ]; then
    echo "SKIP: OPENAI_API_KEY not set"
    exit 0
  fi
  command -v diagrid >/dev/null 2>&1 || { echo "SKIP: diagrid CLI not found"; exit 0; }
  if [ -n "${DIAGRID_API_KEY:-}" ]; then
    diagrid login --api-key "$DIAGRID_API_KEY" >/dev/null 2>&1 \
      || die "diagrid login with DIAGRID_API_KEY failed"
  elif ! diagrid whoami >/dev/null 2>&1; then
    echo "SKIP: DIAGRID_API_KEY not set and not logged in (run diagrid login)"
    exit 0
  fi
}

# Prints the organization name from `diagrid whoami`, for error messages.
diagrid_org() {
  diagrid whoami 2>/dev/null | sed -n 's/^Organization: *\([^(]*[^( ]\).*/\1/p' | head -n 1
}

# Creates ${CI_PROJECT_NAME:-ci-durable-agents-local-$$}, makes it the current project
# and exports DURABLE_AGENTS_PROJECT. Never passes --deploy-managed-kv or
# --deploy-managed-pubsub: the managed workflow store is on by default and is all the
# track needs.
# A refusal because the org is at its project cap exits 1 with a message that says so.
# There is no retry and no waiting: someone holding projects must read as that, not as
# a broken test.
diagrid_project_create() {
  local name="${CI_PROJECT_NAME:-ci-durable-agents-local-$$}" out
  # The default project is the row `diagrid project list` marks with a leading "*".
  PREVIOUS_PROJECT="$(diagrid project list 2>/dev/null | awk '$1 == "*" { print $2; exit }')"
  if out="$(diagrid project create "$name" --wait --use 2>&1)"; then
    DURABLE_AGENTS_PROJECT="$name"
    export DURABLE_AGENTS_PROJECT
    return 0
  fi
  if printf '%s' "$out" | grep -Eiq 'quota|limit|maximum|exceed|too many'; then
    echo "$out" >&2
    die "organization '$(diagrid_org)' is at its project cap, so '$name' was not created; someone is holding projects, delete some and run again (not a test failure)"
  fi
  echo "$out" >&2
  die "diagrid project create $name failed"
}

# Deletes exactly $DURABLE_AGENTS_PROJECT, the name diagrid_project_create made. No
# pattern, no wildcard: the org is shared and a scheduled sweeper owns stale CI projects.
# Safe to call twice and when nothing was created. Does not exit, so it can run in a trap.
diagrid_project_delete() {
  local name="$DURABLE_AGENTS_PROJECT"
  [ -n "$name" ] || return 0
  DURABLE_AGENTS_PROJECT=""
  if ! diagrid project delete "$name" --wait --yes >/dev/null 2>&1; then
    echo "WARNING: could not delete project $name; delete it by hand: diagrid project delete $name" >&2
    return 1
  fi
  # --use made the throwaway project the default: give a developer their own back.
  [ -z "$PREVIOUS_PROJECT" ] || diagrid project use "$PREVIOUS_PROJECT" >/dev/null 2>&1
  return 0
}

# with_project <command...>
# Creates the project, runs the command in a subshell and deletes the project, also when
# the command fails or the run is interrupted. The subshell keeps the command's own EXIT
# trap (start_demo sets one) from replacing the one that deletes the project.
# Returns the command's exit status.
with_project() {
  local rc=0
  trap diagrid_project_delete EXIT
  trap 'diagrid_project_delete; exit 130' INT
  trap 'diagrid_project_delete; exit 143' TERM
  diagrid_project_create
  ( "$@" ) || rc=$?
  diagrid_project_delete
  trap - EXIT INT TERM
  return "$rc"
}

port_in_use() {
  if command -v lsof >/dev/null 2>&1; then
    lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1
  elif command -v nc >/dev/null 2>&1; then
    nc -z localhost "$1" >/dev/null 2>&1
  else
    # Git Bash has neither lsof nor nc: try to connect with bash itself.
    (exec 3<>"/dev/tcp/127.0.0.1/$1") >/dev/null 2>&1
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

# start_demo <demo-dir> [port...]
# The demos' own run command arrives with the demo apps; until then this starts
# `dapr run -f .` in the demo dir, like the other tracks.
# The optional ports are remembered so stop_demo can wait for them to close.
start_demo() {
  [ -d "$1" ] || die "demo dir $1 does not exist"
  DEMO_DIR="$(cd "$1" && pwd)"
  shift
  DEMO_PORTS="$*"
  mkdir -p "$DEMO_DIR/.dapr"
  cd "$DEMO_DIR" || die "cannot cd to $DEMO_DIR"
  dapr run -f . >"$DEMO_DIR/.dapr/smoke-run.log" 2>&1 &
  DEMO_PID=$!
  trap "stop_demo '$DEMO_DIR'" EXIT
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
    [ -n "$busy" ] && echo "WARNING: port(s) $busy still in use after stop_demo; kill the leaked process manually" >&2
  fi
  return 0
}

assert_eq() {
  [ "$1" = "$2" ] || die "$3 (expected '$1', got '$2')"
  echo "PASS: $3"
}
