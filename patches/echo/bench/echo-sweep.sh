#!/bin/sh
# echo-sweep.sh NUMBER TOPO...: for each TX topology, call the phone from Otsvet, let it answer itself,
# measure echo at the default and quietmic mic levels, hang up. Phone: toxblh@$PHONE (default 10.4.160.128).
cd "$(dirname "$0")"
P=${PHONE:-10.4.160.128}; N=$1; shift
ph() { ssh "toxblh@$P" "$@"; }
hang() { ph 'for c in $(mmcli -m any --voice-list-calls | grep -oE "Call/[0-9]+" | cut -d/ -f2); do mmcli -m any -o $c --hangup >/dev/null; done'; }
for t in "$@"; do
  hang; sleep 3
  ph "amixer -q -c0 cset name='VoiceMMode1 TX Topology' $t; bash /tmp/echo-test.sh restore >/dev/null; amixer -q -c0 cset name='VoiceMMode1 TX Topology' $t; sudo systemctl stop autoanswer 2>/dev/null; sudo systemd-run --unit=autoanswer --collect /tmp/autoanswer.sh 60 >/dev/null 2>&1"
  otsvetctl dial "$N" >/dev/null 2>&1
  up=; for i in $(seq 1 25); do sleep 2; ph 'mmcli -m any --voice-list-calls' | grep -q active && { up=1; break; }; done
  [ -n "$up" ] || { echo "$t: call did not come up"; continue; }
  sleep 4
  ./echo-run.sh "$(printf '0x%X' "$t")-std" | tail -9
  ph 'bash /tmp/echo-test.sh quietmic >/dev/null'
  ./echo-run.sh "$(printf '0x%X' "$t")-quiet" | tail -9
  [ -n "$FLOOR" ] && { ph "amixer -q -c0 cset name='DEC7 Volume' 0"; ./echo-run.sh floor | tail -9; }
done
hang; ph 'bash /tmp/echo-test.sh restore >/dev/null'
