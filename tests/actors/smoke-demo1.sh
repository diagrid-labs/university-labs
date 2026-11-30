#!/usr/bin/env bash
# Smoke test for actors Demo 1 (cargo holds): each hold ID is its own actor with its own state,
# bad input is refused before any actor is called, and an idle hold is deactivated and comes
# back with its state, because the state is in Redis and not in memory.
# Usage: smoke-demo1.sh dotnet|python|java|typescript
source "$(dirname "$0")/lib.sh" "$@"

# shellcheck disable=SC2046
assert_ports_free $(demo_ports)

OPS="$(app_dir operations)"
prepare_app "$(demo_dir 1)/$OPS"

# Clean start: no state from an earlier run, in this or another language.
bash "$ROOT/tests/actors/purge.sh" || die "purge.sh failed"

# shellcheck disable=SC2046
start_demo "$(demo_dir 1)" $(demo_ports)
wait_for_sidecar 3540

HOLD_A_ACTIVATED="operations CargoHold hold-a activated"

assert_eq '200 {"holdId":"hold-a","crates":0}' "$(get_json $APP_URL/holds/hold-a)" "a fresh hold has 0 crates"
wait_for_log "$OPS" operations "$HOLD_A_ACTIVATED" 30

post_json $APP_URL/holds/hold-a/crates '{"count":5}' >/dev/null
assert_eq '200 {"holdId":"hold-a","crates":8}' "$(post_json $APP_URL/holds/hold-a/crates '{"count":3}')" "hold-a loaded twice"
wait_for_log "$OPS" operations "operations CargoHold hold-a loaded 3 crates, now 8" 10

assert_eq '200 {"holdId":"hold-b","crates":2}' "$(post_json $APP_URL/holds/hold-b/crates '{"count":2}')" "hold-b loaded once"
assert_eq '200 {"holdId":"hold-a","crates":8}' "$(get_json $APP_URL/holds/hold-a)" "hold-a has its own state"

for body in '{"count":"5"}' '{"count":2.5}' '{}' '{"count":0}'; do
  assert_eq '400 {"error":"INVALID_COUNT"}' "$(post_json $APP_URL/holds/hold-a/crates "$body")" "$body is INVALID_COUNT"
done
assert_eq '400 {"error":"INVALID_ID"}' "$(post_json $APP_URL/holds/Hold_A/crates '{"count":1}')" "Hold_A is INVALID_ID"

# The idle timeout is 15s; Dapr deactivates the idle actor some time after that.
LAST_CALL=$(date +%s)
wait_for_log "$OPS" operations "operations CargoHold hold-a deactivated" 60
echo "INFO: hold-a deactivated about $(( $(date +%s) - LAST_CALL ))s after its last call"

assert_eq '200 {"holdId":"hold-a","crates":8}' "$(get_json $APP_URL/holds/hold-a)" "state survives deactivation"
wait_for_log "$OPS" operations "$HOLD_A_ACTIVATED" 10
assert_eq "2" "$(count_log "$OPS" operations "$HOLD_A_ACTIVATED")" "hold-a activated again"

KEYS="$(docker exec dapr_redis redis-cli --scan --pattern 'operations||*')"
[ -n "$KEYS" ] || die "no operations keys in Redis while the demo runs"
echo "PASS: actor state is stored in Redis"

# The EXIT trap's work, done now so the result can be checked: stop the demo, then purge.
finish
assert_eq "" "$(docker exec dapr_redis redis-cli --scan --pattern 'operations||*')" "purge leaves no operations keys"

echo "Demo 1 ($LANG_ARG) smoke test passed"
