#!/usr/bin/env bash
# Smoke test for workflows-actors Demo 2 (crash halfway): rolls firmware 2.4 out to three hull
# sensor nodes two ways, crashes the apps after the first node, and checks what is left. The
# SensorHub actor is a hand-made orchestrator with no checkpoint: after the crash nothing
# finishes the rollout. The FirmwareRolloutWorkflow checkpoints every step: after the crash it
# carries on by itself.
# Usage: smoke-demo2.sh dotnet|python|java|typescript
source "$(dirname "$0")/lib.sh" "$@"

# shellcheck disable=SC2046
assert_ports_free $(demo_ports)

SENSOR="$(app_dir sensor-grid)"
ENG="$(app_dir engineering)"
prepare_app "$(demo_dir 2)/$SENSOR"
prepare_app "$(demo_dir 2)/$ENG"

# Clean start: no sensor state from an earlier run, in this or another language.
bash "$ROOT/tests/workflows-actors/purge.sh" || die "purge.sh failed"

# shellcheck disable=SC2046
start_demo "$(demo_dir 2)" $(demo_ports)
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

# hub_firmware: prints the firmware of the three nodes of hub-a as "2.4 2.3 2.3".
hub_firmware() {
  get_json $SENSOR_URL/hubs/hub-a | { read -r _ body; echo "$body" | jq -r '[.sensors[].firmware] | join(" ")'; }
}

INSTALLED_A1="sensor-grid HullSensor node-a1 firmware 2.4 installed"
ALL_23='{"hubId":"hub-a","sensors":[{"sensorId":"node-a1","firmware":"2.3"},{"sensorId":"node-a2","firmware":"2.3"},{"sensorId":"node-a3","firmware":"2.3"}]}'
ALL_24='{"hubId":"hub-a","sensors":[{"sensorId":"node-a1","firmware":"2.4"},{"sensorId":"node-a2","firmware":"2.4"},{"sensorId":"node-a3","firmware":"2.4"}]}'

# --- fresh fleet ---
assert_json "200 $ALL_23" "$(get_json $SENSOR_URL/hubs/hub-a)" "a fresh fleet runs 2.3 everywhere"
assert_eq "0" "$(redis_count 'sensor-grid||*node-a1*')" "reading the fleet writes no sensor state"

# --- the actor way: a hand-made orchestrator, crashed halfway ---
# The rollout answers only after all three installs (about 9 s), so curl runs in the background.
# --max-time keeps a hung curl from hanging the test.
CURL_OUT="$(mktemp)"
curl -s --max-time 15 -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' \
  -d '{"version":"2.4"}' "$SENSOR_URL/hubs/hub-a/rollout" >"$CURL_OUT" 2>/dev/null &
CURL_PID=$!
wait_for_log "$SENSOR" sensor-grid "$INSTALLED_A1" 30
# Restart before any assertion that can fail, so a failing test leaves a running demo for
# the EXIT trap to clean up.
crash_demo
START=$(date +%s)
# shellcheck disable=SC2046
start_demo "$(demo_dir 2)" $(demo_ports)
wait_for_sidecars
wait "$CURL_PID"
CURL_CODE="$(cat "$CURL_OUT")"
rm -f "$CURL_OUT"
[ "$CURL_CODE" != "200" ] || die "the rollout curl answered 200 although the demo crashed halfway"
echo "PASS: the rollout curl failed (HTTP '$CURL_CODE')"

# Nothing resumes the rollout: wait 15 s, then the fleet is mixed and nothing was installed again.
sleep $(( 15 - ( $(date +%s) - START ) > 0 ? 15 - ( $(date +%s) - START ) : 0 ))
assert_eq "0" "$(count_log "$SENSOR" sensor-grid 'firmware 2.4 installed')" "nothing installs after the restart"
assert_json "200 {\"hubId\":\"hub-a\",\"sensors\":[{\"sensorId\":\"node-a1\",\"firmware\":\"2.4\"},{\"sensorId\":\"node-a2\",\"firmware\":\"2.3\"},{\"sensorId\":\"node-a3\",\"firmware\":\"2.3\"}]}" \
  "$(get_json $SENSOR_URL/hubs/hub-a)" "a mixed fleet: 2.4, 2.3, 2.3"

# --- the workflow way: the same rollout, crashed at the same moment ---
start_wf /rollouts rolloutId '{"rolloutId":"rollout-001","version":"2.4"}'
assert_eq "rollout-001" "$WF_ID" "rollout started with ID rollout-001"
wait_for_log "$SENSOR" sensor-grid "$INSTALLED_A1" 30
crash_demo
# shellcheck disable=SC2046
start_demo "$(demo_dir 2)" $(demo_ports)
wait_for_sidecars
# No new request: the workflow carries on with the remaining nodes by itself.
wait_for_wf_status /rollouts rollout-001 COMPLETED 30
assert_json '200 {"rolloutId":"rollout-001","status":"COMPLETED","output":{"version":"2.4","sensors":["node-a1","node-a2","node-a3"]}}' \
  "$(wf_get /rollouts rollout-001)" "rollout-001 output"
assert_json "200 $ALL_24" "$(get_json $SENSOR_URL/hubs/hub-a)" "the workflow finished the fleet: 2.4 everywhere"

# The same ID again, after it completed (answers 202 and is COMPLETED again).
start_wf /rollouts rolloutId '{"rolloutId":"rollout-001","version":"2.4"}'
assert_eq "rollout-001" "$WF_ID" "rollout-001 can be started again"
wait_for_wf_status /rollouts rollout-001 COMPLETED 30

# A rollout without a version installs 2.4 (a fresh ID, so the crash legs above are not disturbed).
start_wf /rollouts rolloutId '{"rolloutId":"rollout-002"}'
assert_eq "rollout-002" "$WF_ID" "rollout started with ID rollout-002 and no version"
wait_for_wf_status /rollouts rollout-002 COMPLETED 30
assert_json '200 {"rolloutId":"rollout-002","status":"COMPLETED","output":{"version":"2.4","sensors":["node-a1","node-a2","node-a3"]}}' \
  "$(wf_get /rollouts rollout-002)" "rollout-002 defaults to version 2.4"

# The same ID again while it still runs: the workflow engine refuses a second instance with a
# running ID, and the app answers its WORKFLOW_ERROR body and logs the warning.
start_wf /rollouts rolloutId '{"rolloutId":"rollout-004","version":"2.4"}'
assert_eq "rollout-004" "$WF_ID" "rollout started with ID rollout-004"
assert_json '500 {"error":"WORKFLOW_ERROR"}' "$(post_json $ENG_URL/rollouts '{"rolloutId":"rollout-004","version":"2.4"}')" \
  "starting rollout-004 again while it runs is WORKFLOW_ERROR"
wait_for_log "$ENG" engineering "engineering workflow call failed:" 10
assert_last_log_is_warning "$ENG" engineering "engineering workflow call failed:" "the failed start is logged as a warning"
wait_for_wf_status /rollouts rollout-004 COMPLETED 30

# The exact body `{}` pins the default on both endpoints (the hub call takes about 9 s).
HUB_DEFAULT="$(post_json $SENSOR_URL/hubs/hub-a/rollout '{}')"
assert_eq "200" "${HUB_DEFAULT%% *}" "hub rollout with {} answers 200"
assert_eq "2.4" "$(echo "${HUB_DEFAULT#* }" | jq -r '.version')" "hub rollout with {} completes at version 2.4"
start_wf /rollouts rolloutId '{}'
case "$WF_ID" in rollout-*) echo "PASS: rollouts with {} got the generated ID $WF_ID" ;; *) die "rollouts with {} got ID '$WF_ID', expected rollout-*" ;; esac
wait_for_wf_status /rollouts "$WF_ID" COMPLETED 30
assert_json "200 {\"rolloutId\":\"$WF_ID\",\"status\":\"COMPLETED\",\"output\":{\"version\":\"2.4\",\"sensors\":[\"node-a1\",\"node-a2\",\"node-a3\"]}}" \
  "$(wf_get /rollouts "$WF_ID")" "rollouts with {} defaults to version 2.4"

# --- validation ---
assert_json '400 {"error":"INVALID_VERSION"}' "$(post_json $SENSOR_URL/hubs/hub-a/rollout '{"version":"two"}')" "hub rollout: version two is INVALID_VERSION"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $SENSOR_URL/hubs/Hub_A/rollout '{"version":"2.4"}')" "hub rollout: Hub_A is INVALID_ID"
assert_json '400 {"error":"INVALID_ID"}' "$(get_json $SENSOR_URL/hubs/Hub_A)" "GET Hub_A is INVALID_ID"
assert_json '400 {"error":"INVALID_VERSION"}' "$(post_json $ENG_URL/rollouts '{"rolloutId":"rollout-002","version":"two"}')" "rollouts: version two is INVALID_VERSION"
assert_json '400 {"error":"INVALID_VERSION"}' "$(post_json $ENG_URL/rollouts '{"rolloutId":"rollout-003","version":""}')" "rollouts: an empty version is INVALID_VERSION"
assert_json '400 {"error":"INVALID_VERSION"}' "$(post_json $ENG_URL/rollouts '{"rolloutId":"rollout-003","version":2.4}')" "rollouts: a numeric version is INVALID_VERSION"
assert_json '400 {"error":"INVALID_VERSION"}' "$(post_json $SENSOR_URL/hubs/hub-a/rollout '{"version":""}')" "hub rollout: an empty version is INVALID_VERSION"
assert_json '400 {"error":"INVALID_ID"}' "$(post_json $ENG_URL/rollouts '{"rolloutId":"Rollout_2","version":"2.4"}')" "rollouts: Rollout_2 is INVALID_ID"
assert_json '404 {"error":"ROLLOUT_NOT_FOUND"}' "$(wf_get /rollouts nope)" "unknown rollout"
assert_json '400 {"error":"INVALID_ID"}' "$(wf_get /rollouts Rollout_2)" "GET Rollout_2 is INVALID_ID"

# The EXIT trap's work, done now so the result can be checked: clean up, stop, purge.
finish
assert_eq "0" "$(redis_count 'sensor-grid||*')" "purge leaves no sensor-grid keys"

echo "Demo 2 ($LANG_ARG) smoke test passed"
