#!/usr/bin/env bash
# Clean start for the workflows-actors track: deletes the actor state and reminders that
# earlier runs left behind. Every language and demo uses the actor app ID `sensor-grid`, so
# without this one run's state would carry into the next.
#
# Run it with the demo stopped: a running actor keeps its state in memory and writes it back.
# It only touches `sensor-grid||*` keys and the HullRepair reminders, so other tracks' data
# in the shared Redis is safe, and so are the `engineering` workflows (the smoke tests and
# the README purge those through the Dapr CLI). It never flushes the database.

port_in_use() {
  if command -v lsof >/dev/null 2>&1; then
    lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1
  else
    nc -z localhost "$1" >/dev/null 2>&1
  fi
}

for p in 5601 3560 5301 3530; do
  if port_in_use "$p"; then
    echo "purge.sh: port $p is in use, so the demo is still running. Stop it first." >&2
    exit 1
  fi
done

docker exec dapr_redis sh -c "redis-cli --scan --pattern 'sensor-grid||*' | xargs -r redis-cli DEL" >/dev/null \
  || { echo "purge.sh: could not delete the sensor-grid keys from dapr_redis" >&2; exit 1; }
# Only HullRepair has reminders.
dapr scheduler delete-all actor/HullRepair >/dev/null 2>&1 \
  || echo "purge.sh: WARNING: could not delete the HullRepair reminders" >&2
exit 0
