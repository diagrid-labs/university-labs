#!/usr/bin/env bash
# Runs the durable-agents smoke tests: demos 1 and 2 for each framework.
# Usage: run-all.sh [--framework crewai|langgraph|strands]
# Needs OPENAI_API_KEY and a Diagrid login or DIAGRID_API_KEY; each smoke script reports
# SKIP when they are missing. A demo without a smoke script yet is reported as SKIP, and
# says so. Exits non-zero if any FAIL.

DIR="$(cd "$(dirname "$0")" && pwd)"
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

RESULTS=""
FAILED=0
for fw in $FRAMEWORKS; do
  for demo in $DEMOS; do
    script="$DIR/smoke-demo$demo.sh"
    if [ ! -f "$script" ]; then
      echo "SKIP: smoke-demo$demo.sh does not exist yet"
      result="SKIP"
    elif bash "$script" "$fw"; then
      result="PASS"
    else
      result="FAIL"
      FAILED=1
    fi
    line="$result  demo$demo  $fw"
    echo "$line"
    RESULTS="$RESULTS$line
"
  done
done

echo
echo "==== Summary ===="
printf '%s' "$RESULTS"
exit "$FAILED"
