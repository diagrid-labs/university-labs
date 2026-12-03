#!/usr/bin/env bash
# Smoke test for workflows-actors Demo 1 (a thing and a process): the HullSensor actor is a thing
# with current state that outlives its activation, and the DiagnoseSensorWorkflow is a process
# that runs to the end, leaves only a record, and uses actors inside the sidecar.
# Usage: smoke-demo1.sh dotnet|python|java|typescript
source "$(dirname "$0")/lib.sh" "$@"

# shellcheck disable=SC2046
assert_ports_free $(demo_ports)

SENSOR="$(app_dir sensor-grid)"
ENG="$(app_dir engineering)"
prepare_app "$(demo_dir 1)/$SENSOR"
prepare_app "$(demo_dir 1)/$ENG"

# Clean start: no sensor state from an earlier run, in this or another language.
bash "$ROOT/tests/workflows-actors/purge.sh" || die "purge.sh failed"

# shellcheck disable=SC2046
start_demo "$(demo_dir 1)" $(demo_ports)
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

SENSOR_DEACTIVATED="sensor-grid HullSensor node-a1 deactivated"

# --- the thing: a HullSensor actor ---
assert_json '200 {"sensorId":"node-a1","lastReading":null,"readings":0}' "$(get_json $SENSOR_URL/sensors/node-a1)" "a sensor that never reported"
wait_for_log "$SENSOR" sensor-grid "sensor-grid HullSensor node-a1 activated" 30

post_json $SENSOR_URL/sensors/node-a1/readings '{"hullTempC":41.5}' >/dev/null
post_json $SENSOR_URL/sensors/node-a1/readings '{"hullTempC":41.0}' >/dev/null
assert_json '200 {"sensorId":"node-a1","lastReading":42.0,"readings":3}' \
  "$(post_json $SENSOR_URL/sensors/node-a1/readings '{"hullTempC":42.0}')" "three readings: last 42.0, 3 readings"
wait_for_log "$SENSOR" sensor-grid "sensor-grid HullSensor node-a1 reading 42.0, readings 3" 10
assert_json '200 {"sensorId":"node-a1","lastReading":42.0,"readings":3}' "$(get_json $SENSOR_URL/sensors/node-a1)" "GET answers the same shape"

for body in '{"hullTempC":"95"}' '{}' '{"hullTempC":3000}'; do
  assert_json '400 {"error":"INVALID_READING"}' "$(post_json $SENSOR_URL/sensors/node-a1/readings "$body")" "$body is INVALID_READING"
done
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $SENSOR_URL/sensors/Node_A1/readings '{"hullTempC":41.5}')" "Node_A1 is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(get_json $SENSOR_URL/sensors/Node_A1)" "GET Node_A1 is INVALID_ID"

# The idle timeout is 15s; Dapr deactivates the idle sensor some time after that. Nothing may
# call node-a1 from here until the log line shows up.
LAST_CALL=$(date +%s)

# --- the process: a DiagnoseSensorWorkflow ---
# start_wf expects 202 (or 200) and sets WF_ID from the "runId" key of the answer.
start_wf /diagnostics runId '{"runId":"diag-001","sensorId":"node-a1"}'
assert_eq "diag-001" "$WF_ID" "diagnostics started with run ID diag-001"
wait_for_wf_status /diagnostics diag-001 COMPLETED 10
assert_json '200 {"runId":"diag-001","status":"COMPLETED","output":{"sensorId":"node-a1","power":"OK","signalDb":-42,"calibrationDrift":0.4,"verdict":"PASS"}}' \
  "$(wf_get /diagnostics diag-001)" "diagnostics output"
wait_for_log "$ENG" engineering "engineering diag-001 power OK" 10
wait_for_log "$ENG" engineering "engineering diag-001 signal -42 dB" 10
wait_for_log "$ENG" engineering "engineering diag-001 calibration drift 0.4" 10
wait_for_log "$ENG" engineering "engineering diag-001 verdict PASS" 10
assert_json '404 {"error":"DIAGNOSTICS_NOT_FOUND"}' "$(wf_get /diagnostics nope)" "unknown diagnostics run"
assert_json '400 {"error":"INVALID_ID"}' "$(wf_get /diagnostics Diag_1)" "GET Diag_1 is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $ENG_URL/diagnostics '{"runId":"Diag_1"}')" "diagnostics: Diag_1 is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $ENG_URL/diagnostics '{"runId":"diag-002","sensorId":"Node_A1"}')" "diagnostics: Node_A1 is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $ENG_URL/diagnostics '{"runId":')" "diagnostics: a broken JSON body is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $ENG_URL/diagnostics '{"runId":5}')" "diagnostics: a numeric runId is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $ENG_URL/diagnostics '{"runId":"diag-003","sensorId":true}')" "diagnostics: a boolean sensorId is INVALID_ID"

# The thing outlives its activation; the process only leaves a record.
wait_for_log "$SENSOR" sensor-grid "$SENSOR_DEACTIVATED" 60
echo "INFO: node-a1 deactivated about $(( $(date +%s) - LAST_CALL ))s after its last call"
assert_json '200 {"sensorId":"node-a1","lastReading":42.0,"readings":3}' "$(get_json $SENSOR_URL/sensors/node-a1)" "state survives deactivation"
assert_json '200 {"runId":"diag-001","status":"COMPLETED","output":{"sensorId":"node-a1","power":"OK","signalDb":-42,"calibrationDrift":0.4,"verdict":"PASS"}}' \
  "$(wf_get /diagnostics diag-001)" "the finished run is still COMPLETED"

# --- the reveal: workflows are actors inside the sidecar ---
# engineering lists workflow and activity among its internal actor types, and may list more
# (the retentioner).
TYPES="$(curl -s http://localhost:3530/v1.0/metadata | jq -r '.actorRuntime.activeActors[].type')"
echo "$TYPES" | grep -qx "dapr.internal.default.engineering.workflow" || die "engineering metadata lacks the workflow actor type ($TYPES)"
echo "$TYPES" | grep -qx "dapr.internal.default.engineering.activity" || die "engineering metadata lacks the activity actor type ($TYPES)"
echo "PASS: engineering lists the internal workflow and activity actor types"

# .NET Actors.Next writes sensor-grid||actors-next:HullSensor:node-a1:lastReading, the other
# SDKs sensor-grid||HullSensor||node-a1||lastReading.
[ "$(redis_count 'sensor-grid||*node-a1*')" -gt 0 ] || die "no sensor-grid keys for node-a1 in Redis"
echo "PASS: the sensor state is in Redis"
[ "$(redis_count 'engineering||dapr.internal.default.engineering.workflow||diag-001||*')" -gt 0 ] \
  || die "no engineering workflow keys for diag-001 in Redis"
echo "PASS: the workflow history is in Redis"

# The EXIT trap's work, done now so the result can be checked: clean up, stop, purge.
finish
assert_eq "0" "$(redis_count 'sensor-grid||*')" "purge leaves no sensor-grid keys"

echo "Demo 1 ($LANG_ARG) smoke test passed"
