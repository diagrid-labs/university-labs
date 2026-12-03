#!/usr/bin/env bash
# Smoke test for workflows-actors Demo 5 (better together): the HullSensor actor (sensor-grid)
# takes every reading and notices a hot one. Over 80.0 it starts the HullRepairWorkflow
# (engineering) through service invocation and switches itself to maintenance in the same turn,
# so a second hot reading starts no second repair. The workflow's last activity calls the actor
# back to set it active again, also when the inspection never came (ESCALATED).
# The test runs with the default 300 s inspection timeout, then restarts the demo with
# INSPECTION_TIMEOUT_SECONDS=5 to check the timeout path.
# Usage: smoke-demo5.sh dotnet|python|java|typescript
source "$(dirname "$0")/lib.sh" "$@"

# shellcheck disable=SC2046
assert_ports_free $(demo_ports)

SENSOR="$(app_dir sensor-grid)"
ENG="$(app_dir engineering)"
prepare_app "$(demo_dir 5)/$SENSOR"
prepare_app "$(demo_dir 5)/$ENG"

# Clean start: no sensor state from an earlier run, in this or another language.
bash "$ROOT/tests/workflows-actors/purge.sh" || die "purge.sh failed"

# Both apps read INSPECTION_TIMEOUT_SECONDS from the environment of `dapr run -f .`, which
# passes its own environment on to both apps. Unset means the default, 300 seconds.
unset INSPECTION_TIMEOUT_SECONDS

# shellcheck disable=SC2046
start_demo "$(demo_dir 5)" $(demo_ports)
wait_for_sidecars

# assert_json <expected-json> <"status body"> <message>: compares the status and the JSON body.
# Numbers are compared by value, so 42 and 42.0 are the same (jq 1.7 keeps 42.0 as written,
# so the + 0 turns every number into a plain one first).
assert_json() {
  local want="$1" got="$2" msg="$3" norm='walk(if type == "number" then . + 0 else . end)'
  [ "${want%% *}" = "${got%% *}" ] || die "$msg (expected status ${want%% *}, got '$got')"
  [ "$(echo "${want#* }" | jq -cS "$norm")" = "$(echo "${got#* }" | jq -cS "$norm" 2>/dev/null)" ] \
    || die "$msg (expected '${want#* }', got '${got#* }')"
  echo "PASS: $msg"
}

# wf_field <repairId> <field>: one field of GET /repairs/<repairId> on engineering.
wf_field() {
  wf_get /repairs "$1" | { read -r _ body; echo "$body" | json_field "$2"; }
}

# wait_for_custom_status <repairId> <STATUS> [timeout=15]
wait_for_custom_status() {
  local id="$1" want="$2" timeout="${3:-15}" i=0 status=""
  while [ "$i" -lt "$timeout" ]; do
    status="$(wf_field "$id" customStatus 2>/dev/null)"
    [ "$status" = "$want" ] && { echo "PASS: workflow $id has custom status $want"; return 0; }
    sleep 1
    i=$((i + 1))
  done
  die "workflow $id custom status not $want after ${timeout}s (last: $status)"
}

# assert_log <app-dir> <app> <line>: the line is in the app's newest log, within 10 s.
assert_log() {
  wait_for_log "$1" "$2" "$3" 10
  echo "PASS: $2 logged '$3'"
}

# repair_ids: the repair workflows engineering lists, space separated.
repair_ids() {
  dapr workflow list -a engineering -o json 2>/dev/null | python3 -c '
import json, sys
try:
    rows = json.load(sys.stdin)
except ValueError:
    rows = []
print(" ".join(sorted(r["instanceID"] for r in rows if r["instanceID"].startswith("repair-"))))
'
}

# A reading is POSTed to sensor-grid; the sensor starts any repair itself.
reading() {
  post_json "$SENSOR_URL/sensors/node-a2/readings" "{\"hullTempC\":$1}"
}

# --- a sensor that never reported ---
assert_json '200 {"sensorId":"node-a2","lastReading":null,"readings":0,"mode":"active","repairs":0}' \
  "$(get_json $SENSOR_URL/sensors/node-a2)" "a sensor that never reported is active"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $SENSOR_URL/sensors/Node_A2/readings '{"hullTempC":41.5}')" "Node_A2 is INVALID_ID"
for body in '{"hullTempC":"95"}' '{}' '{"hullTempC":3000}'; do
  assert_json '400 {"error":"INVALID_READING"}' "$(post_json $SENSOR_URL/sensors/node-a2/readings "$body")" "$body is INVALID_READING"
done
assert_json '400 {"error":"INVALID_ID"}' "$(wf_get /repairs Repair_1)" "GET Repair_1 is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $ENG_URL/repairs/Repair_1/inspection '{}')" "inspection: Repair_1 is INVALID_ID"

# --- a normal reading, and exactly the limit: nothing starts ---
assert_json '200 {"sensorId":"node-a2","lastReading":41.5,"readings":1,"mode":"active","repairs":0}' \
  "$(reading 41.5)" "a normal reading starts no repair"
assert_json '200 {"sensorId":"node-a2","lastReading":80.0,"readings":2,"mode":"active","repairs":0}' \
  "$(reading 80.0)" "80.0 is not over the limit"
assert_eq "" "$(repair_ids)" "no repair workflow yet"

# --- a hot reading: the actor starts the workflow and goes into maintenance ---
assert_json '200 {"sensorId":"node-a2","lastReading":95.0,"readings":3,"mode":"maintenance","repairs":1,"repairId":"repair-node-a2-1"}' \
  "$(reading 95.0)" "95.0 starts repair-node-a2-1, the sensor is in maintenance"
WF_IDS="$WF_IDS repair-node-a2-1"
assert_log "$SENSOR" sensor-grid "sensor-grid HullSensor node-a2 reading 95.0 over limit, repair repair-node-a2-1 started"
assert_eq "RUNNING" "$(wf_field repair-node-a2-1 status)" "repair-node-a2-1 is RUNNING in engineering"
assert_eq "repair-node-a2-1" "$(repair_ids)" "engineering lists exactly one repair"

# --- another hot reading while the repair runs: recorded, no second repair ---
assert_json '200 {"sensorId":"node-a2","lastReading":96.0,"readings":4,"mode":"maintenance","repairs":1}' \
  "$(reading 96.0)" "96.0 is recorded, the sensor stays in maintenance, no repairId"
assert_log "$SENSOR" sensor-grid "sensor-grid HullSensor node-a2 reading 96.0 over limit, repair already under way"
assert_eq "repair-node-a2-1" "$(repair_ids)" "still exactly one repair after the second hot reading"

# --- the inspection passes: the workflow hands the sensor back ---
wait_for_custom_status repair-node-a2-1 AWAITING_INSPECTION 20
assert_json '202 {"repairId":"repair-node-a2-1"}' "$(post_json $ENG_URL/repairs/repair-node-a2-1/inspection '{}')" "inspection accepted"
wait_for_wf_status /repairs repair-node-a2-1 COMPLETED 15
assert_eq '{"repairId":"repair-node-a2-1","sensorId":"node-a2","result":"RESTORED"}' "$(wf_field repair-node-a2-1 output)" "repair-node-a2-1 output"
assert_log "$ENG" engineering "engineering repair-node-a2-1 node-a2 restored"
assert_log "$SENSOR" sensor-grid "sensor-grid HullSensor node-a2 repair finished with RESTORED, mode active"
assert_json '200 {"sensorId":"node-a2","lastReading":96.0,"readings":4,"mode":"active","repairs":1}' \
  "$(get_json $SENSOR_URL/sensors/node-a2)" "the sensor is active again after the repair"

# --- the timeout: restart with a 5 second inspection timeout ---
# The sensor's state stays in the store, so the next repair is number 2. Purging the old
# workflows is fine: the sensor does not look at them.
cleanup_all_workflows
stop_demo
export INSPECTION_TIMEOUT_SECONDS=5
# shellcheck disable=SC2046
start_demo "$(demo_dir 5)" $(demo_ports)
wait_for_sidecars
unset INSPECTION_TIMEOUT_SECONDS

assert_json '200 {"sensorId":"node-a2","lastReading":96.0,"readings":4,"mode":"active","repairs":1}' \
  "$(get_json $SENSOR_URL/sensors/node-a2)" "the sensor's state survived the restart"
assert_json '200 {"sensorId":"node-a2","lastReading":95.0,"readings":5,"mode":"maintenance","repairs":2,"repairId":"repair-node-a2-2"}' \
  "$(reading 95.0)" "95.0 starts repair-node-a2-2"
WF_IDS="$WF_IDS repair-node-a2-2"
# About 2 s of dispatch and patch, 10 s of cure and 5 s of timeout.
wait_for_wf_status /repairs repair-node-a2-2 COMPLETED 40
assert_eq '{"repairId":"repair-node-a2-2","sensorId":"node-a2","result":"ESCALATED"}' "$(wf_field repair-node-a2-2 output)" "repair-node-a2-2 output (timeout)"
assert_log "$SENSOR" sensor-grid "sensor-grid HullSensor node-a2 repair finished with ESCALATED, mode active"
assert_json '200 {"sensorId":"node-a2","lastReading":95.0,"readings":5,"mode":"active","repairs":2}' \
  "$(get_json $SENSOR_URL/sensors/node-a2)" "the sensor is active again after an escalated repair"

# --- a retried turn: the repair ID is already running ---
# The actor's turn failed after engineering started the repair, so the sensor still says active
# with repairs 2. The next hot reading asks for repair-node-a2-3, which already runs. The actor
# counts that as started and the sensor goes into maintenance.
start_wf /repairs repairId '{"repairId":"repair-node-a2-3","sensorId":"node-a2"}'
assert_eq "repair-node-a2-3" "$WF_ID" "repair-node-a2-3 started by hand"
assert_json '200 {"sensorId":"node-a2","lastReading":97.0,"readings":6,"mode":"maintenance","repairs":3,"repairId":"repair-node-a2-3"}' \
  "$(reading 97.0)" "a repair ID that already runs counts as started"
assert_json '409 {"error":"REPAIR_ALREADY_EXISTS"}' "$(post_json $ENG_URL/repairs '{"repairId":"repair-node-a2-3","sensorId":"node-a2"}')" "engineering refuses a running repair ID"
assert_eq "repair-node-a2-2 repair-node-a2-3" "$(repair_ids)" "no second repair-node-a2-3 was started"

# The EXIT trap's work, done now so the result can be checked: clean up, stop, purge.
finish
assert_eq "0" "$(redis_count 'sensor-grid||*')" "purge leaves no sensor-grid keys"

echo "Demo 5 ($LANG_ARG) smoke test passed"
