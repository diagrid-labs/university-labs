#!/usr/bin/env bash
# Smoke test for actors Demo 4 (life support): the LifeSupport actor for deck-7 registers the
# AirCheck timer (every 5s) and the ScrubberCycle reminder (every 10s). After an app restart
# without the clean start, only the reminder fires again, because the Scheduler holds it; the timer
# was in the old process's memory. After stop, nothing fires. It checks HTTP behaviour, the
# sidecar's timer and reminder lists and log lines only, so every language passes it.
# Usage: smoke-demo4.sh dotnet|python|java|typescript
source "$(dirname "$0")/lib.sh" "$@"

# shellcheck disable=SC2046
assert_ports_free $(demo_ports)

OPS="$(app_dir operations)"
prepare_app "$(demo_dir 4)/$OPS"

DAPR_URL="http://localhost:3540/v1.0/actors/LifeSupport/deck-7"
AIR="operations LifeSupport deck-7 air check"
SCRUB="operations LifeSupport deck-7 scrubber cycle"

# Clean start: no state or reminders from an earlier run, in this or another language.
bash "$ROOT/tests/actors/purge.sh" || die "purge.sh failed"

# shellcheck disable=SC2046
start_demo "$(demo_dir 4)" $(demo_ports)
wait_for_sidecar 3540

# status_field <field>: prints one counter of deck-7.
status_field() {
  local out
  out="$(get_json "$APP_URL/life-support/deck-7")"
  [ "${out%% *}" = "200" ] || die "GET /life-support/deck-7 returned $out"
  echo "${out#* }" | json_field "$1"
}

# --- Start registers the timer and the reminder, and both fire. ---
assert_eq "202" "$(post_json $APP_URL/life-support/deck-7/start '' | cut -d' ' -f1)" "start deck-7 returns 202"
wait_for_log "$OPS" operations "$AIR 1 (timer)" 12
echo "PASS: the AirCheck timer fired"
wait_for_log "$OPS" operations "$SCRUB 1 (reminder)" 12
echo "PASS: the ScrubberCycle reminder fired"

# The sidecar lists what is registered for the actor.
get_json "$DAPR_URL/timers" | grep -qF '"name":"AirCheck"' || die "/timers doesn't list AirCheck: $(get_json "$DAPR_URL/timers")"
echo "PASS: the sidecar's /timers lists AirCheck"
get_json "$DAPR_URL/reminders" | grep -qF '"name":"ScrubberCycle"' \
  || die "/reminders doesn't list ScrubberCycle: $(get_json "$DAPR_URL/reminders")"
echo "PASS: the sidecar's /reminders lists ScrubberCycle"
# The reminder is a job in the Scheduler.
dapr scheduler list 2>/dev/null | grep -qF "actor/LifeSupport/deck-7/ScrubberCycle" \
  || die "dapr scheduler list doesn't show actor/LifeSupport/deck-7/ScrubberCycle"
echo "PASS: dapr scheduler list shows actor/LifeSupport/deck-7/ScrubberCycle"

# --- Start again replaces the timer instead of adding a second one. ---
# One timer every 5s fires at most 3 times in 12s; two timers would fire about 5 times.
BEFORE="$(count_log "$OPS" operations "$AIR")"
assert_eq "202" "$(post_json $APP_URL/life-support/deck-7/start '' | cut -d' ' -f1)" "start deck-7 again returns 202"
sleep 12
NEW=$(( $(count_log "$OPS" operations "$AIR") - BEFORE ))
[ "$NEW" -le 3 ] || die "start twice doubled the timer: $NEW air checks in 12s (expected at most 3)"
echo "PASS: start twice gives $NEW air checks in 12s (at most 3)"

# --- Restart the app without the clean start. ---
# stop_demo is called directly, not through the EXIT trap, so purge.sh doesn't run and the
# reminder and the counters stay in the Scheduler and the state store.
OLD_LOG="$(app_log "$OPS" operations)"
stop_demo
# Every timer and reminder firing logged one line, and the counters started at 0, so the old log
# holds the final counts of the first run.
AIR_BEFORE="$(grep -cF -- "$AIR" "$OLD_LOG")"
SCRUB_BEFORE="$(grep -cF -- "$SCRUB" "$OLD_LOG")"
echo "before the restart: $AIR_BEFORE air checks, $SCRUB_BEFORE scrubber cycles"

# shellcheck disable=SC2046
start_demo "$(demo_dir 4)" $(demo_ports)
wait_for_sidecar 3540
# Wait for the new run's app log, so the checks below don't read the old one.
i=0
while [ "$(app_log "$OPS" operations)" = "$OLD_LOG" ]; do
  [ "$i" -lt 30 ] || die "no new operations app log after the restart"
  sleep 1
  i=$((i + 1))
done

# The reminder fires into the new process and activates the actor. The timer doesn't: it was in
# the old process's memory. By the time the reminder fired, a timer would have fired too.
wait_for_log "$OPS" operations "$SCRUB" 25
echo "PASS: the reminder fired again after the restart"
assert_eq "0" "$(count_log "$OPS" operations "$AIR")" "no air check after the restart"

SCRUB_AFTER="$(status_field scrubberCycles)"
[ "$SCRUB_AFTER" -gt "$SCRUB_BEFORE" ] \
  || die "scrubberCycles didn't keep counting ($SCRUB_BEFORE before the restart, $SCRUB_AFTER after)"
echo "PASS: scrubberCycles kept counting ($SCRUB_BEFORE -> $SCRUB_AFTER)"
assert_eq "$AIR_BEFORE" "$(status_field airChecks)" "airChecks unchanged since the restart"
assert_eq '200 {"timers":[]}' "$(get_json "$DAPR_URL/timers")" "the sidecar's /timers is empty after the restart"
get_json "$DAPR_URL/reminders" | grep -qF '"name":"ScrubberCycle"' || die "/reminders lost ScrubberCycle after the restart"
echo "PASS: the sidecar's /reminders still lists ScrubberCycle"

# --- Stop unregisters both, and nothing fires. ---
assert_eq "204" "$(post_json $APP_URL/life-support/deck-7/stop '' | cut -d' ' -f1)" "stop deck-7 returns 204"
# Let a callback that was already in flight when stop arrived finish logging before the snapshot.
sleep 2
AIR_STOP="$(count_log "$OPS" operations "$AIR")"
SCRUB_STOP="$(count_log "$OPS" operations "$SCRUB")"
sleep 15
assert_eq "$AIR_STOP $SCRUB_STOP" "$(count_log "$OPS" operations "$AIR") $(count_log "$OPS" operations "$SCRUB")" \
  "no air check or scrubber cycle in the 15s after stop"
assert_eq '200 {"reminders":[]}' "$(get_json "$DAPR_URL/reminders")" "the sidecar's /reminders is empty after stop"

# --- Bad IDs are refused before any actor is called. ---
assert_eq '400 {"error":"INVALID_ID"}' "$(post_json $APP_URL/life-support/Deck_7/start '')" "start Deck_7 is INVALID_ID"
assert_eq '400 {"error":"INVALID_ID"}' "$(post_json $APP_URL/life-support/Deck_7/stop '')" "stop Deck_7 is INVALID_ID"
assert_eq '400 {"error":"INVALID_ID"}' "$(get_json $APP_URL/life-support/Deck_7)" "GET Deck_7 is INVALID_ID"

# The EXIT trap's work, done now so the result can be checked: stop the demo, then purge.
finish
assert_eq "" "$(docker exec dapr_redis redis-cli --scan --pattern 'operations||*')" "purge leaves no operations keys"
assert_eq "" "$(dapr scheduler list 2>/dev/null | grep -F actor/LifeSupport)" "purge leaves no LifeSupport reminders"

echo "Demo 4 ($LANG_ARG) smoke test passed"
