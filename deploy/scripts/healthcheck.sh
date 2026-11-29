#!/bin/bash
# Usage: healthcheck.sh <port>    or    healthcheck.sh idle
set -uo pipefail
BASE=/opt/educloud
if [ "$1" = "idle" ]; then
  if [ "$(cat $BASE/active_color)" = "blue" ]; then PORT=8002; else PORT=8001; fi
else
  PORT="$1"
fi
for i in $(seq 1 15); do
  if curl -fs "http://127.0.0.1:$PORT/health" > /dev/null; then
    echo ">> Health check PASSED on port $PORT"
    exit 0
  fi
  echo "   waiting for port $PORT ... ($i/15)"
  sleep 2
done
echo ">> Health check FAILED on port $PORT"
exit 1