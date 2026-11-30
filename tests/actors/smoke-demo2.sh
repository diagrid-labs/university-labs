#!/usr/bin/env bash
# Smoke test for actors Demo 2 (loading frenzy): 100 concurrent single-crate loads through the
# actor all land (actual 100), the same 100 straight against the State API lose updates
# (actual < 100). It checks HTTP behaviour and log lines only, so every language passes it.
# Usage: smoke-demo2.sh dotnet|python|java|typescript
source "$(dirname "$0")/lib.sh" "$@"

# shellcheck disable=SC2046
assert_ports_free $(demo_ports)

OPS="$(app_dir operations)"
prepare_app "$(demo_dir 2)/$OPS"

# Clean start: no state from an earlier run, in this or another language.
bash "$ROOT/tests/actors/purge.sh" || die "purge.sh failed"

# shellcheck disable=SC2046
start_demo "$(demo_dir 2)" $(demo_ports)
wait_for_sidecar 3540

# frenzy <mode>: POSTs a frenzy for hold-a and prints "<status> <body>".
frenzy() { post_json "$APP_URL/holds/hold-a/frenzy?mode=$1" ''; }

# check_frenzy <mode> <response>: checks status, mode and expected; prints "<actual> <durationMs>".
check_frenzy() {
  local status="${2%% *}" body="${2#* }" field
  [ "$status" = "200" ] || die "frenzy mode=$1 returned $2"
  assert_eq "$1" "$(echo "$body" | json_field mode)" "frenzy mode is $1" >&2
  assert_eq "100" "$(echo "$body" | json_field expected)" "frenzy expected is 100" >&2
  field="$(echo "$body" | json_field durationMs)"
  case "$field" in
    ''|*[!0-9]*) die "durationMs is not an integer: $field" ;;
  esac
  [ "$field" -gt 0 ] || die "durationMs is not > 0: $field"
  echo "$(echo "$body" | json_field actual) $field"
}

# The actor serialises the calls per ID: 100 loads, 100 crates. Each frenzy resets the hold
# first, so repeated runs (and the run right after a direct one) all give 100.
for i in 1 2 3; do
  result="$(check_frenzy actor "$(frenzy actor)")" || exit 1
  assert_eq "100" "${result%% *}" "actor frenzy $i: actual is 100"
  echo "INFO: actor frenzy $i took ${result##* } ms"
done

# Straight against the State API the writes overwrite each other: updates are lost.
for i in 1 2 3; do
  result="$(check_frenzy direct "$(frenzy direct)")" || exit 1
  [ "${result%% *}" -lt 100 ] || die "direct frenzy $i: actual is ${result%% *}, expected fewer than 100"
  echo "PASS: direct frenzy $i: actual is ${result%% *} (< 100), took ${result##* } ms"
done

wait_for_log "$OPS" operations "operations frenzy hold-a mode=actor expected=100 actual=100 durationMs=" 10

assert_eq '400 {"error":"INVALID_MODE"}' "$(post_json $APP_URL/holds/hold-a/frenzy '')" "no mode is INVALID_MODE"
assert_eq '400 {"error":"INVALID_MODE"}' "$(post_json "$APP_URL/holds/hold-a/frenzy?mode=chaos" '')" "mode=chaos is INVALID_MODE"
assert_eq '400 {"error":"INVALID_ID"}' "$(post_json "$APP_URL/holds/Hold_A/frenzy?mode=actor" '')" "Hold_A is INVALID_ID"

# The EXIT trap's work, done now so the result can be checked: stop the demo, then purge.
finish
assert_eq "" "$(docker exec dapr_redis redis-cli --scan --pattern 'operations||*')" "purge leaves no operations keys"

echo "Demo 2 ($LANG_ARG) smoke test passed"
