#!/bin/bash
# Observe an existing GPS Test session. Only satellite sentences, no coordinates.
set -eu
umask 077
cd "$(dirname "$0")"
log=$(mktemp sky-XXXXXXXX)
echo "$log"
end=$((SECONDS + 1200))
while ((SECONDS < end)); do
    date -u +%FT%TZ
    timeout 5 mmcli -m any --location-get | grep -oE '\$[A-Z]{2}GS[AV],[^[:space:]]+' || echo no-data
    sleep 5
done >>"$log"
