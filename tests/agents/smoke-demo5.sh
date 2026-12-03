#!/usr/bin/env bash
# Smoke test for Demo 5 (workflow that calls two agents as child workflows).
# Needs OPENAI_API_KEY; skips when it is not set.
# Usage: smoke-demo5.sh
source "$(dirname "$0")/lib.sh"
require_key

DEMO="$AGENTS_DIR/demo5-workflow-agents"

write_secrets
assert_ports_free 5501 5502 3550 3551 3552
clean_start

start_demo "$DEMO" 5501 5502 3550 3551 3552
wait_for_log "$DEMO/workflow" workflow "Workflow started:" 120
PARENT="$(sed -n 's/.*Workflow started: *\([0-9a-f-]*\).*/\1/p' "$(app_log "$DEMO/workflow" workflow)" | head -n 1)"
[ -n "$PARENT" ] || die "could not read the workflow instance id"
echo "PASS: workflow started ($PARENT)"

wait_for_log "$DEMO/workflow" workflow "Final Recommendation" 150
echo "PASS: workflow printed the final recommendation"
wait_for_log "$DEMO/triage-agent" triage-agent "get_customer_info" 10
echo "PASS: triage agent called get_customer_info"
wait_for_log "$DEMO/workflow" workflow "Triage result" 10
wait_for_log "$DEMO/workflow" workflow "Recommendation:" 10
echo "PASS: workflow printed the triage result and the recommendation"

# Exactly two agent child workflows: without the per-agent registry team the agents
# call each other as tools and this number grows.
CHILDREN=0
for app in triage-agent expert-agent; do
  n="$(dapr workflow list -a "$app" -o ids 2>/dev/null | grep -c "^$PARENT:")"
  CHILDREN=$((CHILDREN + n))
done
assert_eq 2 "$CHILDREN" "agent child workflows of the parent workflow"
