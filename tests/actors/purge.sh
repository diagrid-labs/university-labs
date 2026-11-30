#!/usr/bin/env bash
# Clean start for the actors track: deletes the actor state and reminders that earlier runs
# left behind. Every language and demo uses the app ID `operations`, so without this one
# run's state would carry into the next.
#
# Run it with the demo stopped: a running actor keeps its state in memory and writes it back.
# It only touches this app's keys (`operations||*`), so other tracks' data in the shared Redis
# is safe. It never flushes the database.

port_in_use() {
  if command -v lsof >/dev/null 2>&1; then
    lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1
  else
    nc -z localhost "$1" >/dev/null 2>&1
  fi
}

for p in 5401 3540; do
  if port_in_use "$p"; then
    echo "purge.sh: port $p is in use, so the demo is still running. Stop it first." >&2
    exit 1
  fi
done

docker exec dapr_redis sh -c "redis-cli --scan --pattern 'operations||*' | xargs -r redis-cli DEL" >/dev/null \
  || { echo "purge.sh: could not delete the operations keys from dapr_redis" >&2; exit 1; }
# Only LifeSupport has reminders.
dapr scheduler delete-all actor/LifeSupport >/dev/null 2>&1 \
  || echo "purge.sh: WARNING: could not delete the LifeSupport reminders" >&2
exit 0
