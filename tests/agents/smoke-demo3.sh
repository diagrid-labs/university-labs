#!/usr/bin/env bash
# Smoke test for Demo 3 (durable agent started by a pub/sub message).
# Needs OPENAI_API_KEY; skips when it is not set.
# Usage: smoke-demo3.sh
source "$(dirname "$0")/lib.sh"
require_key

DEMO="$AGENTS_DIR/demo3-durable-agent-pubsub"
APP="$DEMO/durable-agent-subscriber"

write_secrets
assert_ports_free 3550
clean_start

start_demo "$DEMO" 3550
wait_for_sidecar 3550 90
sleep 5   # the app subscribes to its topics after the sidecar is up

dapr publish --publish-app-id durable-agent-subscriber --pubsub agent-pubsub \
  --topic weather.requests --data '{"task": "What is the weather in London?"}' >/dev/null \
  || die "dapr publish failed"
echo "PASS: published a task to weather.requests"

wait_for_log "$APP" durable-agent-subscriber "slow_weather_func(tool)" 90
echo "PASS: agent called slow_weather_func"

# The log has one WeatherAgent(assistant) block for the tool call, one for the final
# answer and one for the summary.
i=0
while [ "$(count_log "$APP" durable-agent-subscriber 'WeatherAgent(assistant):')" -lt 3 ]; do
  i=$((i + 1))
  [ "$i" -le 60 ] || { demo_log_tail; die "no final assistant message after the tool result"; }
  sleep 1
done
echo "PASS: agent printed a final assistant message"
