#!/usr/bin/env bash
# Smoke test for Demo 1 (LLM client through the Dapr Conversation API).
# Needs OPENAI_API_KEY; skips when it is not set.
# Usage: smoke-demo1.sh
source "$(dirname "$0")/lib.sh"
require_key

DEMO="$AGENTS_DIR/demo1-llm-client"

write_secrets
assert_ports_free 3550

start_demo "$DEMO" 3550
wait_for_log "$DEMO/llm-client" llm-client "Response:" 60
echo "PASS: llm-client printed a response"

# The sidecar log must not report an error for the llm-provider component.
sleep 2
dlog="$(daprd_log "$DEMO/llm-client" llm-client)"
[ -n "$dlog" ] || die "no sidecar log for llm-client"
if grep -i "error" "$dlog" | grep -qi "llm-provider"; then
  grep -i "error" "$dlog" | grep -i "llm-provider" >&2
  die "sidecar log has an error for llm-provider"
fi
echo "PASS: sidecar log has no error for llm-provider"
