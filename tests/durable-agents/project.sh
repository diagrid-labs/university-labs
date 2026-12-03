#!/usr/bin/env bash
# Creates and deletes the throwaway Diagrid project the durable-agents smoke tests use.
#
#   project.sh --self-test   create a project, check it exists, delete it, check it is gone
#
#   PASS: project created and selected
#   PASS: project deleted
#
# Exits 1 with "FAIL: <what>" otherwise, and 0 with SKIP when there is neither a
# DIAGRID_API_KEY nor a diagrid login. It does not need OPENAI_API_KEY.

source "$(dirname "$0")/lib.sh" || { echo "FAIL: lib.sh not found" >&2; exit 1; }

self_test() {
  # Only the Diagrid half: the self-test never calls OpenAI. A skip exits 0 here, not
  # SKIP_EXIT, because this script is run by hand and the brief says SKIP exits 0.
  local rc=0
  (require_diagrid) || rc=$?
  case "$rc" in
    0) ;;
    "$SKIP_EXIT") exit 0 ;;
    *) exit "$rc" ;;
  esac
  # Safety net: delete the project even when an assertion dies below.
  trap diagrid_project_delete EXIT
  diagrid_project_create
  local name="$DURABLE_AGENTS_PROJECT"
  diagrid project get "$name" >/dev/null 2>&1 || die "project $name not found after create"
  echo "PASS: project created and selected"
  diagrid_project_delete
  if diagrid project get "$name" >/dev/null 2>&1; then
    die "project $name still exists after delete"
  fi
  echo "PASS: project deleted"
}

case "${1:-}" in
  --self-test) self_test ;;
  *) echo "usage: project.sh --self-test" >&2; exit 2 ;;
esac
