#!/bin/sh
# Answer incoming calls on the OnePlus for N seconds (argv 1), then stop.
end=$(( $(date +%s) + ${1:-120} ))
while [ "$(date +%s)" -lt "$end" ]; do
  for c in $(mmcli -m any --voice-list-calls 2>/dev/null | grep -oE '/Call/[0-9]+ incoming \(ringing-in\)' | grep -oE '[0-9]+' | head -1); do
    mmcli -m any -o "$c" --accept && echo "answered call $c at $(date +%T)"
  done
  sleep 1
done
