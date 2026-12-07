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

# Name of the project this run created or is creating. Empty when there is none (or it is deleted).
DURABLE_AGENTS_PROJECT=""

# The project that was the default before --use replaced it; put back after the delete.
PREVIOUS_PROJECT=""

# Pid of the background `diagrid project create`, so with_project can stop it on a signal.
CREATE_PID=""

# Output of a `diagrid project get` that could not answer, for the error message, and
# whether that call was stopped because it hit its time limit rather than failing on its own.
EXISTS_ERROR=""
EXISTS_TIMED_OUT=""

# Seconds a credential-sensitive diagrid call may run before it is stopped. The project
# check is on the critical path of every run; the org lookup only decorates a failure
# message, so it gets a short one.
EXISTS_TIMEOUT=60
ORG_TIMEOUT=10

# Set by resolve_timeout_tool: the command that applies those limits (`timeout`, or
# `gtimeout` from Homebrew coreutils), or empty when neither is installed.
TIMEOUT_BIN=""
TIMEOUT_RESOLVED=""

die() {
  echo "FAIL: $*" >&2
  exit 1
}

# Exit status of a script that skipped itself. run-all.sh reports it as SKIP, not PASS.
# Chosen to avoid 1 (FAIL), 2 (usage) and 126-130 (shell and signals).
SKIP_EXIT=75

# Prints the SKIP reason and exits with SKIP_EXIT.
skip() {
  echo "SKIP: $*"
  exit "$SKIP_EXIT"
}

# Skips when there is no OpenAI key. The demos call OpenAI.
require_openai_key() {
  [ -n "${OPENAI_API_KEY:-}" ] || skip "OPENAI_API_KEY not set"
}

# True when the Diagrid CLI has stored credentials. Looks at the file instead of running
# `diagrid whoami`: on a logged-out machine whoami starts a device-code login and tries to
# open a browser, which a probe must never do. Git Bash sets HOME to the Windows profile.
diagrid_has_credentials() {
  [ -s "${HOME:-${USERPROFILE:-}}/.diagrid/creds" ]
}

# Skips unless a Diagrid login is available: DIAGRID_API_KEY is set (CI), or the CLI has
# stored credentials (a developer who has run `diagrid login`). The key is logged in first;
# existing credentials are used as they are. Keys never reach stdout.
# A stored login that has expired passes this check and fails at project create instead.
require_diagrid() {
  command -v diagrid >/dev/null 2>&1 || skip "diagrid CLI not found"
  if [ -n "${DIAGRID_API_KEY:-}" ]; then
    diagrid login --api-key "$DIAGRID_API_KEY" >/dev/null 2>&1 \
      || die "diagrid login with DIAGRID_API_KEY failed"
  elif ! diagrid_has_credentials; then
    skip "DIAGRID_API_KEY not set and not logged in (run diagrid login)"
  fi
}

# What the smoke scripts call: both halves. project.sh needs only require_diagrid.
require_keys() {
  require_openai_key
  require_diagrid
}

# Prints the organization name from `diagrid whoami`, for error messages. Only called
# once a login is known to exist. diagrid_guarded stops the call after ORG_TIMEOUT seconds
# when a timeout command is installed; with none it runs unbounded, and resolve_timeout_tool
# has already warned about that.
diagrid_org() {
  diagrid_guarded "$ORG_TIMEOUT" whoami 2>/dev/null \
    | sed -n 's/^Organization: *\([^(]*[^( ]\).*/\1/p' | head -n 1
}

# Decides once which command bounds the credential-sensitive calls, and says so when there
# is none. MUST be called from a plain statement, never inside `$(...)`: a command
# substitution is a subshell, so the result and the "already warned" flag would be thrown
# away and the warning would print again -- or, with the caller's stderr redirected into a
# variable, not print at all. Callers invoke it before the first guarded call, so the
# warning reaches the terminal before the unbounded wait it is warning about, not after.
resolve_timeout_tool() {
  [ -z "$TIMEOUT_RESOLVED" ] || return 0
  TIMEOUT_RESOLVED=1
  if command -v timeout >/dev/null 2>&1; then
    TIMEOUT_BIN=timeout
  elif command -v gtimeout >/dev/null 2>&1; then
    TIMEOUT_BIN=gtimeout
  else
    TIMEOUT_BIN=""
    echo "WARNING: neither timeout nor gtimeout is installed (brew install coreutils); a stale diagrid login would wait for a device-code login with no time limit" >&2
  fi
}

# diagrid_guarded <seconds> <diagrid args...>
# Runs a diagrid command that needs valid credentials without letting an expired login take
# over the run. A stale login makes the CLI start a device-code login and wait for it.
#   - stdin is closed.
#   - BROWSER=/bin/false stops it opening a browser where it goes through xdg-open (Linux).
#     The CLI uses the pkg/browser library and does not read BROWSER itself, so on Windows and
#     macOS a browser may still open; the time limit is what bounds the wait there.
#   - the call is stopped after <seconds> when resolve_timeout_tool found a timeout command;
#     with neither installed it runs unbounded and resolve_timeout_tool has already warned.
# Exits 124 when the limit was hit, which is how a caller tells a limit from a CLI error.
diagrid_guarded() {
  local secs="$1"
  shift
  if [ -n "$TIMEOUT_BIN" ]; then
    BROWSER=/bin/false "$TIMEOUT_BIN" "$secs" diagrid "$@" </dev/null
  else
    BROWSER=/bin/false diagrid "$@" </dev/null
  fi
}

# True when `diagrid project get <name>` finds the project. Returns 2 when it cannot tell
# (anything other than a clean "not found"), so callers never treat an outage as absence.
# On a 2 it leaves the CLI's output in EXISTS_ERROR, and EXISTS_TIMED_OUT set when the call
# was stopped at the limit instead of failing by itself.
diagrid_project_exists() {
  local out rc=0
  EXISTS_TIMED_OUT=""
  out="$(diagrid_guarded "$EXISTS_TIMEOUT" project get "$1" 2>&1)" || rc=$?
  [ "$rc" = 0 ] && return 0
  # The CLI's wording for a missing project: "Failed to get project: resource not found".
  printf '%s' "$out" | grep -q 'Failed to get project: resource not found' && return 1
  EXISTS_ERROR="$out"
  # `timeout` exits 124 when it stopped the command.
  if [ -n "$TIMEOUT_BIN" ] && [ "$rc" = 124 ]; then
    EXISTS_TIMED_OUT=1
  fi
  return 2
}

# Creates ${CI_PROJECT_NAME:-ci-durable-agents-local-$$}, makes it the current project
# and exports DURABLE_AGENTS_PROJECT. Never passes --deploy-managed-kv or
# --deploy-managed-pubsub: the managed workflow store is on by default and is all the
# track needs.
# The name is checked first and the run refuses a name that already exists, so a project
# somebody else made is never adopted and later deleted. Once the name is known to be free
# DURABLE_AGENTS_PROJECT is set before the create: a create that is interrupted or times
# out after the project exists still gets cleaned up by diagrid_project_delete.
# Any other failed create exits 1 after echoing the CLI's output, with a message that names
# the project cap as a possible cause without claiming it.
# There is no retry and no waiting: someone holding projects must read as that, not as
# a broken test.
diagrid_project_create() {
  local name="${CI_PROJECT_NAME:-ci-durable-agents-local-$$}" out tmp rc=0
  # Before the first guarded call, and from a plain statement, so the no-timeout warning
  # is on the terminal before the call it bounds rather than after it comes back.
  resolve_timeout_tool
  diagrid_project_exists "$name" || rc=$?
  case "$rc" in
    0) die "project $name already exists; refusing to use or delete it" ;;
    1) ;;
    *) echo "$EXISTS_ERROR" >&2
       if [ -n "$EXISTS_TIMED_OUT" ]; then
         die "cannot tell whether project $name exists: diagrid project get was stopped after hitting the ${EXISTS_TIMEOUT}s limit. The text above is the CLI's; an expired login waits for a device-code login, so run diagrid login (or set DIAGRID_API_KEY)"
       fi
       die "cannot tell whether project $name exists; if the output above mentions a login, it has expired: run diagrid login (or set DIAGRID_API_KEY)" ;;
  esac
  rc=0
  # The default project is the row `diagrid project list` marks with a leading "*".
  PREVIOUS_PROJECT="$(diagrid project list 2>/dev/null | awk '$1 == "*" { print $2; exit }')"
  DURABLE_AGENTS_PROJECT="$name"
  export DURABLE_AGENTS_PROJECT
  # In the background with `wait`, so with_project's signal trap runs at once instead of
  # after the ~15 s create has finished.
  tmp="$(mktemp)"
  diagrid project create "$name" --wait --use >"$tmp" 2>&1 &
  CREATE_PID=$!
  wait "$CREATE_PID" || rc=$?
  CREATE_PID=""
  out="$(cat "$tmp")"
  rm -f "$tmp"
  [ "$rc" = 0 ] && return 0
  # The create was refused because the name is taken (someone else won a race, or the get
  # check was wrong): that project is not ours, so the trap must not delete it.
  # Only the CLI's confirmed wording counts (1.149.0: A project named "x" already exists).
  # Matching likely-looking words as well would, on a false hit, clear DURABLE_AGENTS_PROJECT
  # for a project this run really did create and leak it.
  if printf '%s' "$out" | grep -qF "A project named \"$name\" already exists"; then
    DURABLE_AGENTS_PROJECT=""
    echo "$out" >&2
    die "project $name already exists (created by someone else); not deleting it"
  fi
  # Do not guess which failure it was: the CLI's own text is above. No retry, no waiting.
  echo "$out" >&2
  die "diagrid project create $name failed (see the CLI output above). A possible cause is that organization '$(diagrid_org)' is at its project cap; if so, someone is holding projects: delete some and run again. Not retrying."
}

# Deletes exactly $DURABLE_AGENTS_PROJECT, the name diagrid_project_create made. No
# pattern, no wildcard: the org is shared and a scheduled sweeper owns stale CI projects.
# Safe to call twice, when nothing was created and when the create failed before the
# project existed. Does not exit, so it can run in a trap.
diagrid_project_delete() {
  local name="$DURABLE_AGENTS_PROJECT" rc=0
  [ -n "$name" ] || return 0
  DURABLE_AGENTS_PROJECT=""
  diagrid_project_exists "$name" || rc=$?
  if [ "$rc" = 1 ]; then
    : # the create failed before the project existed: nothing to delete
  elif ! diagrid project delete "$name" --wait --yes >/dev/null 2>&1; then
    echo "WARNING: could not delete project $name; delete it by hand: diagrid project delete $name" >&2
    return 1
  fi
  # --use made the throwaway project the default: give a developer their own back.
  [ -z "$PREVIOUS_PROJECT" ] || diagrid project use "$PREVIOUS_PROJECT" >/dev/null 2>&1
  return 0
}

# Stops the background command of with_project: TERM to its process tree so its own EXIT
# trap (stop_demo) runs, then KILL if it is still there after 20 s.
stop_command() {
  local pid="$1" i=0
  kill_tree "$pid"
  while [ "$i" -lt 20 ] && kill -0 "$pid" 2>/dev/null; do
    sleep 1
    i=$((i + 1))
  done
  kill -9 "$pid" >/dev/null 2>&1
  wait "$pid" >/dev/null 2>&1
}

# with_project <command...>
# Creates the project, runs the command and deletes the project, also when the command
# fails or the run is interrupted. Returns the command's exit status.
# The command runs in a background subshell and the parent `wait`s: bash defers a trap
# while a foreground child runs, so a SIGTERM from a cancelled CI job would only be handled
# after the command ended, and a runner that follows up with SIGKILL would leak the project.
# A signal interrupts `wait`, the command is stopped, then the project is deleted. The
# subshell also keeps the command's own EXIT trap (start_demo sets one) from replacing
# the one that deletes the project.
with_project() {
  local rc=0 child=""
  _wp_signal() {
    [ -z "$CREATE_PID" ] || stop_command "$CREATE_PID"
    [ -z "$child" ] || stop_command "$child"
    diagrid_project_delete
    trap - EXIT INT TERM
    exit "$1"
  }
  trap diagrid_project_delete EXIT
  trap '_wp_signal 130' INT
  trap '_wp_signal 143' TERM
  diagrid_project_create
  ( "$@" ) &
  child=$!
  wait "$child" || rc=$?
  child=""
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
