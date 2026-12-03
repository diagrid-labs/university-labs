#!/usr/bin/env bash
# Smoke test for Demo 4 (workflow with two LLM activities).
# Needs OPENAI_API_KEY; skips when it is not set.
# Usage: smoke-demo4.sh
source "$(dirname "$0")/lib.sh"
require_key

DEMO="$AGENTS_DIR/demo4-workflow-llm"
APP="$DEMO/workflow-llms"

write_secrets
assert_ports_free 3550

start_demo "$DEMO" 3550
wait_for_log "$APP" workflow-llms "Workflow started:" 90
echo "PASS: workflow started"
wait_for_log "$APP" workflow-llms "Final Blog Post" 120
echo "PASS: workflow printed the final blog post"
