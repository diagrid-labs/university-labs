#!/usr/bin/env bash
# Runs every Dapr Agents smoke test: demos 1-5.
# Usage: run-all.sh [--demo N]
# Needs OPENAI_API_KEY; each demo reports SKIP when it is not set.
# A demo without a smoke script yet is reported as SKIP. Exits non-zero if any FAIL.

DIR="$(cd "$(dirname "$0")" && pwd)"
DEMOS="1 2 3 4 5"

usage() {
  echo "usage: run-all.sh [--demo 1-5]" >&2
  exit 2
}

while [ $# -gt 0 ]; do
  case "$1" in
    --demo)
      [ $# -ge 2 ] || usage
      case "$2" in [1-5]) DEMOS="$2" ;; *) usage ;; esac
      shift 2 ;;
    *) usage ;;
  esac
done

RESULTS=""
FAILED=0
for demo in $DEMOS; do
  script="$DIR/smoke-demo$demo.sh"
  if [ ! -f "$script" ]; then
    result="SKIP"
  elif bash "$script"; then
    result="PASS"
  else
    result="FAIL"
    FAILED=1
  fi
  line="$result  demo$demo"
  echo "$line"
  RESULTS="$RESULTS$line
"
done

echo
echo "==== Summary ===="
printf '%s' "$RESULTS"
exit "$FAILED"
