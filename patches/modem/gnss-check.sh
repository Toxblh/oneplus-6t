#!/bin/sh
# Run as root on the phone. Only print satellite data, never coordinates.
set -eu
loc() { LC_ALL=C qmicli -p -d qrtr://0 "$@"; }
loc --loc-get-engine-lock
loc --loc-get-nmea-types
loc --loc-get-operation-mode
session=23
client=$(loc --loc-start --loc-session-id="$session" --client-no-release-cid)
cid=$(printf '%s\n' "$client" | awk '/CID:/ {print $NF}' | tr -cd '0-9')
test -n "$cid"
trap 'loc --client-cid="$cid" --loc-stop --loc-session-id="$session"' EXIT
trap 'exit 1' HUP INT TERM
for sample in 1 2 3; do
    report=$(loc --client-cid="$cid" --client-no-release-cid --loc-get-gnss-sv-info --loc-timeout=7) || report=""
    printf "%s\n" "$report" |
        awk '/system:/ {sys=$NF} /satellite id:/ {id=$NF} /SNR:/ {printf "%s %s %.1f\n",sys,id,$NF} /satellites detected/ {print}'
    mmcli -m any --location-get | grep -E 'GSV,|GSA,' || :
    sleep 2
done
