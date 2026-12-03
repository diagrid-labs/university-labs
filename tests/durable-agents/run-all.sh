#!/usr/bin/env bash
# Runs the durable-agents smoke tests: demos 1 and 2 for each framework.
# Usage: run-all.sh [--framework crewai|langgraph|strands]
# Needs OPENAI_API_KEY and a Diagrid login or DIAGRID_API_KEY. A smoke script that cannot
# run exits with lib.sh's SKIP_EXIT, and the summary shows SKIP with the reason, so a
# skipped run is never read as a pass. A demo without a smoke script yet is a SKIP too.
# Exits non-zero only if something FAILed.

DIR="$(cd "$(dirname "$0")" && pwd)"
SKIP_EXIT=75 # keep in step with lib.sh
FRAMEWORKS="crewai langgraph strands"
DEMOS="1 2"

usage() {
  echo "usage: run-all.sh [--framework crewai|langgraph|strands]" >&2
  exit 2
}

while [ $# -gt 0 ]; do
  case "$1" in
    --framework)
      [ $# -ge 2 ] || usage
      case "$2" in crewai|langgraph|strands) FRAMEWORKS="$2" ;; *) usage ;; esac
      shift 2 ;;
    *) usage ;;
  esac
done

OUT="$(mktemp)"
trap 'rm -f "$OUT"' EXIT

RESULTS=""
FAILED=0
for fw in $FRAMEWORKS; do
  for demo in $DEMOS; do
    script="$DIR/smoke-demo$demo.sh"
    reason=""
    if [ ! -f "$script" ]; then
      result="SKIP"
      reason="smoke-demo$demo.sh does not exist yet"
      echo "SKIP: $reason"
    else
      bash "$script" "$fw" 2>&1 | tee "$OUT"
      rc="${PIPESTATUS[0]}"
      if [ "$rc" = 0 ]; then
        result="PASS"
      elif [ "$rc" = "$SKIP_EXIT" ]; then
        result="SKIP"
        reason="$(sed -n 's/^SKIP: *//p' "$OUT" | head -n 1)"
      else
        result="FAIL"
        FAILED=1
      fi
    fi
    line="$result  demo$demo  $fw"
    [ -z "$reason" ] || line="$line  ($reason)"
    echo "$line"
    RESULTS="$RESULTS$line
"
  done
done

echo
echo "==== Summary ===="
printf '%s' "$RESULTS"
exit "$FAILED"
