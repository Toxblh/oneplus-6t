#!/bin/sh
# echo-run.sh LABEL: during an Otsvet call, send bench/sent.wav into the call and record what returns.
# The call's two Bluetooth streams are moved to two null sinks for the run and moved back after.
set -e
cd "$(dirname "$0")"
L=${1:-run}
pactl list short sinks | grep -q echo_inj || pactl load-module module-null-sink sink_name=echo_inj rate=16000 channels=1 >/dev/null
pactl list short sinks | grep -q echo_cap || pactl load-module module-null-sink sink_name=echo_cap rate=16000 channels=1 >/dev/null
# the short listing has no names: take the stream whose node.name is the phone's Bluetooth node
find() { pactl list "$1" | awk -v k="$2" '/^(Sink Input|Source Output) #/ {id=substr($NF,2)} index($0, k) {print id; exit}'; }
si=$(find sink-inputs 'node.name = "bluez_input.')
so=$(find source-outputs 'node.name = "bluez_output.')
[ -n "$si" ] && [ -n "$so" ] || { echo "no call streams"; exit 1; }
osink=$(pactl list short sink-inputs | awk -v i="$si" '$1==i {print $2}')
osrc=$(pactl list short source-outputs | awk -v i="$so" '$1==i {print $2}')
pactl move-sink-input "$si" echo_cap
pactl move-source-output "$so" echo_inj.monitor
parecord -d echo_cap.monitor --rate=16000 --channels=1 --format=s16le --file-format=wav "got-$L.wav" &
rec=$!
sleep 0.3
paplay -d echo_inj sent.wav
sleep 1
kill $rec; wait $rec 2>/dev/null || true
pactl move-sink-input "$si" "$osink" || true
pactl move-source-output "$so" "$osrc" || true
python3 -I echo-measure.py analyse sent.wav "got-$L.wav" "$L"
python3 -I echo-measure.py bursts sent.wav "got-$L.wav" "$L"
