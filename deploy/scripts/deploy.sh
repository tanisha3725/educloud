#!/bin/bash
# Installs a build into the IDLE slot (the one users are NOT using right now).
# Usage: deploy.sh <build_number> <artifacts_bucket>
set -euo pipefail

BUILD="$1"
BUCKET="$2"
BASE=/opt/educloud
ACTIVE=$(cat "$BASE/active_color")
if [ "$ACTIVE" = "blue" ]; then IDLE=green; else IDLE=blue; fi
RELEASE="$BASE/releases/$BUILD"

echo ">> Live slot: $ACTIVE | installing build $BUILD into idle slot: $IDLE"

rm -rf "$RELEASE"
mkdir -p "$RELEASE"
aws s3 cp "s3://$BUCKET/builds/educloud-$BUILD.tar.gz" "/tmp/educloud-$BUILD.tar.gz" --only-show-errors
tar -xzf "/tmp/educloud-$BUILD.tar.gz" -C "$RELEASE"
rm -f "/tmp/educloud-$BUILD.tar.gz"

python3 -m venv "$RELEASE/venv"
"$RELEASE/venv/bin/pip" install --quiet --upgrade pip
"$RELEASE/venv/bin/pip" install --quiet -r "$RELEASE/requirements.txt"

ln -sfn "$RELEASE" "$BASE/$IDLE"
sudo /usr/bin/systemctl restart "educloud-$IDLE"
echo "$(date '+%F %T') build $BUILD installed in $IDLE slot" >> "$BASE/deploy.log"

# Keep only the 5 newest releases (never delete what blue/green point to)
cd "$BASE/releases"
KEEP_BLUE=$(readlink -f "$BASE/blue" || true)
KEEP_GREEN=$(readlink -f "$BASE/green" || true)
for dir in $(ls -1 | sort -n | head -n -5); do
  if [ "$BASE/releases/$dir" != "$KEEP_BLUE" ] && [ "$BASE/releases/$dir" != "$KEEP_GREEN" ]; then
    rm -rf "$dir"
  fi
done
echo ">> Done. Idle slot $IDLE now runs build $BUILD"