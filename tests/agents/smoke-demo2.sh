#!/usr/bin/env bash
# Smoke test for Demo 2 (durable agent behind an HTTP endpoint), including a restart
# in the middle of a run.
# Needs OPENAI_API_KEY; skips when it is not set.
# Usage: smoke-demo2.sh
source "$(dirname "$0")/lib.sh"
require_key

DEMO="$AGENTS_DIR/demo2-durable-agent-http"
APP="$DEMO/durable-agent"

write_secrets
assert_ports_free 5501 3550
clean_start

# Run 1: the agent calls the weather tool and the instance completes.
start_demo "$DEMO" 5501 3550
wait_for_http "http://localhost:5501/openapi.json" 90
ID="$(start_agent_run 5501 'What is the weather in London?')"
echo "PASS: POST /agent/run returned instance $ID"
wait_for_completed 5501 "$ID" 120
echo "PASS: instance reached COMPLETED"
log_has "$APP" durable-agent "slow_weather_func" || die "app log has no slow_weather_func"
echo "PASS: app log shows slow_weather_func"
stop_demo "$DEMO"

# Run 2: stop the app while the tool runs, restart, and the same instance completes.
start_demo "$DEMO" 5501 3550
wait_for_http "http://localhost:5501/openapi.json" 90
ID2="$(start_agent_run 5501 'What is the weather in London?')"
wait_for_log "$APP" durable-agent "Function name: slow_weather_func" 60
stop_demo "$DEMO"
echo "PASS: app stopped while the tool was running"

start_demo "$DEMO" 5501 3550
wait_for_http "http://localhost:5501/openapi.json" 90
wait_for_completed 5501 "$ID2" 120
echo "PASS: same instance $ID2 reached COMPLETED after the restart"
wait_for_log "$APP" durable-agent "slow_weather_func(tool)" 30
if log_has "$APP" durable-agent "Function name: slow_weather_func"; then
  die "restarted log repeats the LLM tool call; the first LLM call was not skipped"
fi
echo "PASS: restarted log has the tool result but no repeated LLM call"
