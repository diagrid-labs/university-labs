#!/usr/bin/env bash
# Smoke test for actors Demo 3 (quartermaster): the Quartermaster actor moves crates between two
# CargoHold actors through actor-to-actor calls. A transfer that's too big is refused without
# changing either hold, ten concurrent transfers keep the total, and bad input is refused before
# any actor is called. It checks HTTP behaviour and log lines only, so every language passes it.
# Usage: smoke-demo3.sh dotnet|python|java|typescript
source "$(dirname "$0")/lib.sh" "$@"

# shellcheck disable=SC2046
assert_ports_free $(demo_ports)

OPS="$(app_dir operations)"
prepare_app "$(demo_dir 3)/$OPS"

# Clean start: no state from an earlier run, in this or another language.
bash "$ROOT/tests/actors/purge.sh" || die "purge.sh failed"

# shellcheck disable=SC2046
start_demo "$(demo_dir 3)" $(demo_ports)
wait_for_sidecar 3540

# transfer <body>: POSTs a transfer and prints "<status> <body>".
transfer() { post_json "$APP_URL/transfers" "$1"; }

# crates <holdId>: prints the crate count of a hold.
crates() {
  local out
  out="$(get_json "$APP_URL/holds/$1")"
  [ "${out%% *}" = "200" ] || die "GET /holds/$1 returned $out"
  echo "${out#* }" | json_field crates
}

# --- A transfer moves crates from one hold to the other. ---
assert_eq '200 {"holdId":"hold-a","crates":10}' "$(post_json $APP_URL/holds/hold-a/crates '{"count":10}')" "hold-a loaded with 10"
assert_eq '200 {"transfers":1,"from":{"holdId":"hold-a","crates":6},"to":{"holdId":"hold-b","crates":4}}' \
  "$(transfer '{"from":"hold-a","to":"hold-b","count":4}')" "transfer of 4 from hold-a to hold-b"
wait_for_log "$OPS" operations "operations Quartermaster meridian moved 4 crates from hold-a to hold-b" 10
assert_eq '200 {"transfers":1}' "$(get_json $APP_URL/quartermaster)" "quartermaster counted 1 transfer"

# --- A transfer that's too big is refused, and nothing changes. ---
assert_eq '409 {"error":"INSUFFICIENT_CRATES"}' "$(transfer '{"from":"hold-a","to":"hold-b","count":50}')" "transfer of 50 is INSUFFICIENT_CRATES"
wait_for_log "$OPS" operations "operations Quartermaster meridian refused 50 crates from hold-a: INSUFFICIENT_CRATES" 10
assert_eq "6" "$(crates hold-a)" "hold-a unchanged after the refusal"
assert_eq "4" "$(crates hold-b)" "hold-b unchanged after the refusal"
assert_eq '200 {"transfers":1}' "$(get_json $APP_URL/quartermaster)" "a refused transfer isn't counted"

# --- Ten concurrent 1-crate transfers keep the total. ---
# hold-a needs 10 crates for all ten to succeed, so top it up from 6 to 10. The total across both
# holds is then 14, and it must still be 14 afterwards: each hold takes one call at a time, and so
# does the quartermaster, so no crate is lost or counted twice.
assert_eq '200 {"holdId":"hold-a","crates":10}' "$(post_json $APP_URL/holds/hold-a/crates '{"count":4}')" "hold-a topped up to 10"
# The results go in the demo's git-ignored .dapr folder, so a failed run leaves nothing in /tmp.
TMP="$DEMO_DIR/.dapr/smoke-transfers"
rm -rf "$TMP"
mkdir -p "$TMP"
PIDS=""
for i in 1 2 3 4 5 6 7 8 9 10; do
  transfer '{"from":"hold-a","to":"hold-b","count":1}' >"$TMP/$i" &
  PIDS="$PIDS $!"
done
# Wait for these ten only: a bare `wait` would also wait for the `dapr run` in the background.
# shellcheck disable=SC2086
wait $PIDS
for i in 1 2 3 4 5 6 7 8 9 10; do
  assert_eq "200" "$(cut -d' ' -f1 <"$TMP/$i")" "concurrent transfer $i succeeded" >/dev/null
done
rm -rf "$TMP"
echo "PASS: all ten concurrent transfers succeeded"
A="$(crates hold-a)"
B="$(crates hold-b)"
assert_eq "14" "$((A + B))" "hold-a + hold-b is still 14 (hold-a $A, hold-b $B)"
assert_eq "0" "$A" "hold-a is empty"
assert_eq '200 {"transfers":11}' "$(get_json $APP_URL/quartermaster)" "quartermaster counted 11 transfers"

# --- Bad input is refused before any actor is called. ---
# The checks run in this order: the from ID, the to ID, the count, then from = to. A field that is
# missing or has the wrong JSON type fails its own check, and a body that isn't a JSON object
# fails the first one (INVALID_ID).
assert_eq '400 {"error":"SAME_HOLD"}' "$(transfer '{"from":"hold-a","to":"hold-a","count":1}')" "from = to is SAME_HOLD"
for body in '{"from":"hold-a","to":"hold-b","count":0}' '{"from":"hold-a","to":"hold-b","count":"5"}' \
  '{"from":"hold-a","to":"hold-b","count":2.5}' '{"from":"hold-a","to":"hold-b"}' \
  '{"from":"hold-a","to":"hold-a","count":0}'; do
  assert_eq '400 {"error":"INVALID_COUNT"}' "$(transfer "$body")" "$body is INVALID_COUNT"
done
for body in '{"from":"Hold_A","to":"hold-b","count":1}' '{"from":"hold-a","to":"Hold_B","count":1}' \
  '{"to":"hold-b","count":1}' '{"from":7,"to":"hold-b","count":1}' '{"from":"Hold_A","to":"hold-b","count":0}' \
  'not json' '[]'; do
  assert_eq '400 {"error":"INVALID_ID"}' "$(transfer "$body")" "$body is INVALID_ID"
done
assert_eq '200 {"transfers":11}' "$(get_json $APP_URL/quartermaster)" "bad input isn't counted"

# The EXIT trap's work, done now so the result can be checked: stop the demo, then purge.
finish
assert_eq "" "$(docker exec dapr_redis redis-cli --scan --pattern 'operations||*')" "purge leaves no operations keys"

echo "Demo 3 ($LANG_ARG) smoke test passed"
