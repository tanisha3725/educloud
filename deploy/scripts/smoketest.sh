#!/bin/bash
# Usage: smoketest.sh <build_number>  - checks the LIVE site (through Nginx) serves this build.
set -uo pipefail
BUILD="$1"
for i in $(seq 1 5); do
  if curl -fs http://127.0.0.1/version | grep -Eq "\"version\": ?\"$BUILD\""; then
    echo ">> Smoke test PASSED: live site is serving build $BUILD"
    exit 0
  fi
  sleep 2
done
echo ">> Smoke test FAILED: live site is not serving build $BUILD"
exit 1