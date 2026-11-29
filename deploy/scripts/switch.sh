#!/bin/bash
# Moves LIVE traffic to the other slot (blue <-> green) with zero downtime.
set -euo pipefail
BASE=/opt/educloud
UPSTREAMS=/etc/nginx/educloud/upstreams.conf
ACTIVE=$(cat "$BASE/active_color")
if [ "$ACTIVE" = "blue" ]; then
  NEW=green; NEW_PORT=8002; OLD_PORT=8001
else
  NEW=blue; NEW_PORT=8001; OLD_PORT=8002
fi

# Never send users to a slot that is not healthy
"$BASE/scripts/healthcheck.sh" "$NEW_PORT"

cp "$UPSTREAMS" "$UPSTREAMS.bak"
cat > "$UPSTREAMS" <<EOF
upstream educloud_live    { server 127.0.0.1:$NEW_PORT; }
upstream educloud_staging { server 127.0.0.1:$OLD_PORT; }
EOF

if ! sudo /usr/sbin/nginx -t; then
  echo ">> Nginx config test failed - restoring previous config"
  mv "$UPSTREAMS.bak" "$UPSTREAMS"
  exit 1
fi
# 'reload' lets current requests finish, so users see no downtime
sudo /usr/bin/systemctl reload nginx
echo "$NEW" > "$BASE/active_color"
echo "$(date '+%F %T') LIVE traffic switched $ACTIVE -> $NEW (port $NEW_PORT)" >> "$BASE/deploy.log"
echo ">> Live traffic is now on $NEW (port $NEW_PORT)"