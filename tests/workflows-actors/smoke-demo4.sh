#!/usr/bin/env bash
# Smoke test for workflows-actors Demo 4 (waiting): the same hull repair done twice. The
# HullRepair actor (sensor-grid) is a workflow written by hand: a stage in its state, a reminder
# for the cure, a reminder for the inspection timeout, and a cancel. The HullRepairWorkflow
# (engineering) is the same process as straight-line code: a durable timer and an external event
# with a timeout. The test runs both with the default 300 s inspection timeout, then restarts the
# demo with INSPECTION_TIMEOUT_SECONDS=5 to check the timeout path.
# Usage: smoke-demo4.sh dotnet|python|java|typescript
source "$(dirname "$0")/lib.sh" "$@"

# shellcheck disable=SC2046
assert_ports_free $(demo_ports)

SENSOR="$(app_dir sensor-grid)"
ENG="$(app_dir engineering)"
prepare_app "$(demo_dir 4)/$SENSOR"
prepare_app "$(demo_dir 4)/$ENG"

# Clean start: no repair state or reminders from an earlier run, in this or another language.
bash "$ROOT/tests/workflows-actors/purge.sh" || die "purge.sh failed"

# Both apps read INSPECTION_TIMEOUT_SECONDS from the environment of `dapr run -f .`, which
# passes its own environment on to both apps. Unset means the default, 300 seconds.
unset INSPECTION_TIMEOUT_SECONDS

# shellcheck disable=SC2046
start_demo "$(demo_dir 4)" $(demo_ports)
wait_for_sidecars

# assert_json <expected-json> <"status body"> <message>: compares the status and the JSON body.
assert_json() {
  local want="$1" got="$2" msg="$3"
  [ "${want%% *}" = "${got%% *}" ] || die "$msg (expected status ${want%% *}, got '$got')"
  [ "$(echo "${want#* }" | jq -cS .)" = "$(echo "${got#* }" | jq -cS . 2>/dev/null)" ] \
    || die "$msg (expected '${want#* }', got '${got#* }')"
  echo "PASS: $msg"
}

# actor_field <repairId> <field>: one field of GET /actor-repairs/<repairId>.
actor_field() {
  get_json "$SENSOR_URL/actor-repairs/$1" | { read -r _ body; echo "$body" | json_field "$2"; }
}

# wait_for_actor_stage <repairId> <STAGE> [timeout=15]
wait_for_actor_stage() {
  local id="$1" want="$2" timeout="${3:-15}" i=0 stage=""
  while [ "$i" -lt "$timeout" ]; do
    stage="$(actor_field "$id" stage 2>/dev/null)"
    [ "$stage" = "$want" ] && { echo "PASS: actor $id is $want"; return 0; }
    sleep 1
    i=$((i + 1))
  done
  die "actor $id not $want after ${timeout}s (last stage: $stage)"
}

# wf_field <repairId> <field>: one field of GET /repairs/<repairId>.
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

# assert_steps <app-dir> <app> <repairId> <sensorId>: the five steps of a repair that was
# inspected. The text is the same in both apps, only the app ID prefix differs.
assert_steps() {
  assert_log "$1" "$2" "$2 $3 drone dispatched to $4"
  assert_log "$1" "$2" "$2 $3 patch applied"
  assert_log "$1" "$2" "$2 $3 sealant cured"
  assert_log "$1" "$2" "$2 $3 inspection passed"
  assert_log "$1" "$2" "$2 $3 $4 restored"
}

NOT_AWAITING='409 {"error":"NOT_AWAITING_INSPECTION"}'

# --- the actor way ---
assert_json '404 {"error":"REPAIR_NOT_FOUND"}' "$(get_json $SENSOR_URL/actor-repairs/nope)" "unknown actor repair"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $SENSOR_URL/actor-repairs '{"repairId":"Repair_1","sensorId":"node-a2"}')" "actor repair: Repair_1 is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $SENSOR_URL/actor-repairs '{"repairId":"repair-001","sensorId":"Node_A2"}')" "actor repair: Node_A2 is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $SENSOR_URL/actor-repairs '{"repairId":"repair-001"}')" "actor repair: a missing sensorId is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $SENSOR_URL/actor-repairs/Repair_1/inspection '{}')" "actor inspection: Repair_1 is INVALID_ID"

assert_json '202 {"repairId":"repair-001"}' "$(post_json $SENSOR_URL/actor-repairs '{"repairId":"repair-001","sensorId":"node-a2"}')" "actor repair-001 started"
assert_json '200 {"repairId":"repair-001","sensorId":"node-a2","stage":"CURING","result":null}' \
  "$(get_json $SENSOR_URL/actor-repairs/repair-001)" "actor repair-001 is CURING"
assert_json "$NOT_AWAITING" "$(post_json $SENSOR_URL/actor-repairs/repair-001/inspection '{}')" "actor: an early inspection is refused"
wait_for_actor_stage repair-001 AWAITING_INSPECTION 15
assert_json '202 {"repairId":"repair-001"}' "$(post_json $SENSOR_URL/actor-repairs/repair-001/inspection '{}')" "actor: inspection accepted"
assert_json '200 {"repairId":"repair-001","sensorId":"node-a2","stage":"COMPLETED","result":"RESTORED"}' \
  "$(get_json $SENSOR_URL/actor-repairs/repair-001)" "actor repair-001 is COMPLETED, RESTORED"
assert_json "$NOT_AWAITING" "$(post_json $SENSOR_URL/actor-repairs/repair-001/inspection '{}')" "actor: an inspection on a finished repair is refused"
assert_steps "$SENSOR" sensor-grid repair-001 node-a2

# --- the workflow way ---
assert_json '404 {"error":"REPAIR_NOT_FOUND"}' "$(wf_get /repairs nope)" "unknown repair"
assert_json '404 {"error":"REPAIR_NOT_FOUND"}' "$(post_json $ENG_URL/repairs/nope/inspection '{}')" "inspection on an unknown repair"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $ENG_URL/repairs '{"repairId":"Repair_2","sensorId":"node-a2"}')" "repair: Repair_2 is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $ENG_URL/repairs '{"repairId":"repair-002","sensorId":"Node_A2"}')" "repair: Node_A2 is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $ENG_URL/repairs '{"repairId":"repair-002"}')" "repair: a missing sensorId is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(wf_get /repairs Repair_2)" "GET Repair_2 is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $ENG_URL/repairs/Repair_2/inspection '{}')" "inspection: Repair_2 is INVALID_ID"

start_wf /repairs repairId '{"repairId":"repair-002","sensorId":"node-a2"}'
assert_eq "repair-002" "$WF_ID" "repair started with ID repair-002"
wait_for_custom_status repair-002 CURING 10
wait_for_custom_status repair-002 AWAITING_INSPECTION 15
assert_json '202 {"repairId":"repair-002"}' "$(post_json $ENG_URL/repairs/repair-002/inspection '{}')" "workflow: inspection accepted"
wait_for_wf_status /repairs repair-002 COMPLETED 15
assert_eq '{"repairId":"repair-002","sensorId":"node-a2","result":"RESTORED"}' "$(wf_field repair-002 output)" "repair-002 output"
assert_json "409 {\"error\":\"NOT_AWAITING_INSPECTION\"}" "$(post_json $ENG_URL/repairs/repair-002/inspection '{}')" "workflow: an inspection on a finished repair is refused"
assert_steps "$ENG" engineering repair-002 node-a2

# --- an early inspection: the workflow keeps the event and uses it after the cure ---
start_wf /repairs repairId '{"repairId":"repair-003","sensorId":"node-a2"}'
wait_for_custom_status repair-003 CURING 10
assert_json '202 {"repairId":"repair-003"}' "$(post_json $ENG_URL/repairs/repair-003/inspection '{}')" "workflow: an early inspection is accepted"
# No further call: the buffered event is used as soon as the cure is done.
wait_for_wf_status /repairs repair-003 COMPLETED 20
assert_eq '{"repairId":"repair-003","sensorId":"node-a2","result":"RESTORED"}' "$(wf_field repair-003 output)" "repair-003 output (early inspection)"

# --- the timeout: restart with a 5 second inspection timeout ---
# Same cleanup, stop and purge as the EXIT trap, then start again with the variable set. It
# reaches both apps because `dapr run -f .` starts them with its own environment.
cleanup_all_workflows
stop_demo
bash "$ROOT/tests/workflows-actors/purge.sh" || die "purge.sh failed"
export INSPECTION_TIMEOUT_SECONDS=5
# shellcheck disable=SC2046
start_demo "$(demo_dir 4)" $(demo_ports)
wait_for_sidecars
unset INSPECTION_TIMEOUT_SECONDS

assert_json '202 {"repairId":"repair-004"}' "$(post_json $SENSOR_URL/actor-repairs '{"repairId":"repair-004","sensorId":"node-a2"}')" "actor repair-004 started"
start_wf /repairs repairId '{"repairId":"repair-005","sensorId":"node-a2"}'
assert_eq "repair-005" "$WF_ID" "repair started with ID repair-005"
# About 2 s of dispatch and patch, 10 s of cure and 5 s of timeout.
wait_for_actor_stage repair-004 COMPLETED 40
assert_json '200 {"repairId":"repair-004","sensorId":"node-a2","stage":"COMPLETED","result":"ESCALATED"}' \
  "$(get_json $SENSOR_URL/actor-repairs/repair-004)" "actor repair-004 ended ESCALATED"
wait_for_wf_status /repairs repair-005 COMPLETED 40
assert_eq '{"repairId":"repair-005","sensorId":"node-a2","result":"ESCALATED"}' "$(wf_field repair-005 output)" "repair-005 output (timeout)"
assert_log "$SENSOR" sensor-grid "sensor-grid repair-004 node-a2 restored"
assert_log "$ENG" engineering "engineering repair-005 node-a2 restored"
assert_eq "0" "$(count_log "$SENSOR" sensor-grid 'sensor-grid repair-004 inspection passed')" "actor repair-004 logged no inspection"
assert_eq "0" "$(count_log "$ENG" engineering 'engineering repair-005 inspection passed')" "workflow repair-005 logged no inspection"
assert_json "$NOT_AWAITING" "$(post_json $SENSOR_URL/actor-repairs/repair-004/inspection '{}')" "actor: an inspection after the timeout is refused"
assert_json "$NOT_AWAITING" "$(post_json $ENG_URL/repairs/repair-005/inspection '{}')" "workflow: an inspection after the timeout is refused"

# --- leave one repair waiting, then clean up with the apps still running ---
assert_json '202 {"repairId":"repair-006"}' "$(post_json $SENSOR_URL/actor-repairs '{"repairId":"repair-006","sensorId":"node-a2"}')" "actor repair-006 started"
start_wf /repairs repairId '{"repairId":"repair-006","sensorId":"node-a2"}'
wait_for_custom_status repair-006 CURING 10
cleanup_all_workflows
LEFT="$(dapr workflow list -a engineering -o json 2>/dev/null | python3 -c '
import json, sys
try:
    rows = json.load(sys.stdin)
except ValueError:
    rows = []
print(" ".join(r["instanceID"] for r in rows if r["instanceID"].startswith("repair-")))
')"
assert_eq "" "$LEFT" "no repair workflows are left in engineering"

# The EXIT trap's work, done now so the result can be checked: clean up, stop, purge.
finish
assert_eq "0" "$(redis_count 'sensor-grid||*')" "purge leaves no sensor-grid keys"

echo "Demo 4 ($LANG_ARG) smoke test passed"
