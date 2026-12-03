#!/usr/bin/env bash
# Smoke test for workflows-actors Demo 3 (the telemetry firehose): one sensor sends 100 readings
# one after the other, once as HullSensor actor calls and once as one RecordReadingWorkflow per
# reading. The lesson is storage, not speed: the actor keeps 2 keys, the 100 workflows leave 800
# (8 per workflow: metadata, customStatus, history-000000 to history-000005), and a purge removes
# them. durationMs is reported but never compared: the demo makes no speed claim.
# Usage: smoke-demo3.sh dotnet|python|java|typescript
source "$(dirname "$0")/lib.sh" "$@"

# The number of readings in a burst, and the keys one workflow leaves (spike A8.4).
BURST_READINGS=100
KEYS_PER_WORKFLOW=8

# shellcheck disable=SC2046
assert_ports_free $(demo_ports)

SENSOR="$(app_dir sensor-grid)"
ENG="$(app_dir engineering)"
prepare_app "$(demo_dir 3)/$SENSOR"
prepare_app "$(demo_dir 3)/$ENG"

# Clean start: no sensor state from an earlier run, in this or another language.
bash "$ROOT/tests/workflows-actors/purge.sh" || die "purge.sh failed"

# shellcheck disable=SC2046
start_demo "$(demo_dir 3)" $(demo_ports)
wait_for_sidecars

# assert_json <expected-json> <"status body"> <message>: compares the status and the JSON body.
# Numbers are compared by value (jq 1.7 keeps 42.0 as written, so the + 0 normalises them).
assert_json() {
  local want="$1" got="$2" msg="$3" norm='walk(if type == "number" then . + 0 else . end)'
  [ "${want%% *}" = "${got%% *}" ] || die "$msg (expected status ${want%% *}, got '$got')"
  [ "$(echo "${want#* }" | jq -cS "$norm")" = "$(echo "${got#* }" | jq -cS "$norm" 2>/dev/null)" ] \
    || die "$msg (expected '${want#* }', got '${got#* }')"
  echo "PASS: $msg"
}

# burst <sensorId> <query>: POST to the burst endpoint with an empty body. A burst of workflows
# can take several seconds, so the timeout is longer than post_json's. Prints "<status> <body>".
burst() {
  local out
  out="$(curl -s --max-time 120 -w '\n%{http_code}' -X POST "$ENG_URL/sensors/$1/burst$2")" \
    || die "POST burst $1$2 failed"
  echo "$(echo "$out" | tail -n 1) $(echo "$out" | sed '$d')"
}

# assert_burst <mode> <"status body">: 200, the mode, the number of readings, an integer
# durationMs. The duration is only shown, never compared.
assert_burst() {
  local mode="$1" got="$2"
  [ "${got%% *}" = "200" ] || die "burst mode=$mode: expected status 200, got '$got'"
  echo "${got#* }" | jq -e --arg mode "$mode" --argjson n "$BURST_READINGS" \
    '(keys_unsorted == ["mode","readings","durationMs"]) and .mode == $mode and .readings == $n and (.durationMs | type == "number" and . == floor and . >= 0)' >/dev/null \
    || die "burst mode=$mode: unexpected body '${got#* }'"
  echo "PASS: burst mode=$mode sent $BURST_READINGS readings"
  echo "INFO: mode=$mode durationMs=$(echo "${got#* }" | jq -r .durationMs)"
}

# --- the actor way: one HullSensor, 100 calls ---
assert_burst actor "$(burst node-a1 '?mode=actor')"
wait_for_log "$ENG" engineering "engineering burst node-a1 mode=actor readings=$BURST_READINGS durationMs=" 10
# Reading i (1 to 100) is 40 + (i % 5) * 0.5, so the 100th is 40.0.
assert_json '200 {"sensorId":"node-a1","lastReading":40.0,"readings":100}' "$(get_json $SENSOR_URL/sensors/node-a1)" "the sensor holds 100 readings, the last 40.0"
# The actor keeps its last reading and its count: 2 keys. .NET Actors.Next may write a few more
# bookkeeping keys, so the bound is 5, far below the 800 the workflows leave.
ACTOR_KEYS="$(redis_count 'sensor-grid||*')"
[ "$ACTOR_KEYS" -ge 1 ] && [ "$ACTOR_KEYS" -le 5 ] || die "expected at most 5 sensor-grid keys after 100 readings, got $ACTOR_KEYS"
echo "PASS: 100 readings left $ACTOR_KEYS sensor-grid keys"

# --- the workflow way: 100 workflows, one per reading ---
assert_eq "0" "$(redis_count 'engineering||*||reading-*')" "no reading workflows before the burst"
assert_burst workflow "$(burst node-a1 '?mode=workflow')"
wait_for_log "$ENG" engineering "engineering burst node-a1 mode=workflow readings=$BURST_READINGS durationMs=" 10
# Every workflow leaves metadata, customStatus and six history events.
assert_eq "$((BURST_READINGS * KEYS_PER_WORKFLOW))" "$(redis_count 'engineering||*||reading-*')" "100 workflows left 800 keys"

# The purge needs the sidecar, so it runs while the apps are up. It removes only this burst's
# reading- workflows, not every finished engineering workflow: on a shared machine the others
# belong to other terminals.
READING_IDS="$(dapr workflow list -a engineering -o json 2>/dev/null | python3 -c '
import json, sys
try:
    rows = json.load(sys.stdin)
except ValueError:
    rows = []
print(" ".join(r["instanceID"] for r in rows if r["instanceID"].startswith("reading-")))
')"
[ "$(echo $READING_IDS | wc -w | tr -d ' ')" -eq "$BURST_READINGS" ] \
  || die "expected $BURST_READINGS reading- workflows, found: $READING_IDS"
for id in $READING_IDS; do
  with_timeout 15 dapr workflow purge "$id" -a engineering >/dev/null 2>&1 || die "dapr workflow purge $id failed"
done
assert_eq "0" "$(redis_count 'engineering||*||reading-*')" "the purge removed the 800 keys"

# --- invalid modes ---
assert_json '400 {"error":"INVALID_MODE"}' "$(burst node-a1 '?mode=chaos')" "mode=chaos is INVALID_MODE"
assert_json '400 {"error":"INVALID_MODE"}' "$(burst node-a1 '')" "no mode is INVALID_MODE"
assert_json '400 {"error":"INVALID_ID"}' "$(burst Node_A1 '?mode=actor')" "Node_A1 is INVALID_ID"

# The EXIT trap's work, done now so the result can be checked: clean up, stop, purge.
finish
assert_eq "0" "$(redis_count 'sensor-grid||*')" "purge leaves no sensor-grid keys"

echo "Demo 3 ($LANG_ARG) smoke test passed"
