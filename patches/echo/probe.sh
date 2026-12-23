#!/bin/bash
# usage: probe.sh <tx_topology_decimal>
export XDG_RUNTIME_DIR=/run/user/$(id -u)
T=$1
mmcli -m any --voice-list-calls 2>/dev/null | grep -q "/Call/" && { echo "CALL ACTIVE - abort"; exit 1; }
echo 'module q6voice_common +p; module q6voice +p; module q6cvp +p; module q6mvm +p; module q6voice_dai +p' | sudo tee /sys/kernel/debug/dynamic_debug/control >/dev/null
pactl set-card-profile alsa_card.platform-sound "Voice Call"; sleep 1
amixer -q -c0 cset name='VoiceMMode1 TX Topology' $T
amixer -c0 cget name='VoiceMMode1 TX Topology' | grep ': values'
sudo dmesg -C
timeout 3 arecord -q -D hw:0,6 -f S16_LE -r 8000 -c 1 /dev/null & 
timeout 3 aplay -q -D hw:0,6 -f S16_LE -r 8000 -c 1 /dev/zero &
wait
sudo dmesg | grep -vi slim | tail -40
amixer -q -c0 cset name='VoiceMMode1 TX Topology' 69489
pactl set-card-profile alsa_card.platform-sound HiFi
echo 'module q6voice_common -p; module q6voice -p; module q6cvp -p; module q6mvm -p; module q6voice_dai -p' | sudo tee /sys/kernel/debug/dynamic_debug/control >/dev/null
