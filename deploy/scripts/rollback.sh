#!/bin/bash
# Rollback = send live traffic back to the other slot, which still runs the previous version.
set -euo pipefail
echo "$(date '+%F %T') ROLLBACK requested" >> /opt/educloud/deploy.log
exec /opt/educloud/scripts/switch.sh