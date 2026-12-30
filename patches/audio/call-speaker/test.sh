#!/bin/bash
# The loudspeaker button without a call and without sound (the microphone is cut in the codec): the
# microphone's PCM must stay open, the voice must move, the slider must reach the amplifier.
export XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
mmcli -m any --voice-list-calls | grep -q 'No calls' || { echo call; exit 3; }
echo spk | sudo tee /sys/power/wake_lock >/dev/null
c() { busctl --user call org.mobian_project.CallAudio /org/mobian_project/CallAudio org.mobian_project.CallAudio "$@" >/dev/null; }
trap 'c EnableSpeaker b false; c SelectMode u 0; kill $K $P 2>/dev/null; echo spk | sudo tee /sys/power/wake_unlock >/dev/null' EXIT
show() {
	echo "$1: voice $(amixer -c0 cget name='QUAT_MI2S_RX Voice Mixer VoiceMMode1' | grep -o 'values=o.*' | sed 's/.*=on/loudspeaker/; s/.*=off/earpiece/')" \
	     "amp $(amixer -c0 cget name='mono Amp Volume' | sed -n 's/^ *: values=//p') slider $(pactl list sinks | grep -A12 'Voice_Call' | grep -om1 '[0-9]*%')" \
	     "mic $(sed -n 's/^\(state\|trigger_time\) *: *//p' /proc/asound/card0/pcm1c/sub0/status | tr '\n' ' ') $(pactl list cards | sed -n 's/.*Active Profile: //p' | head -1)"
}
c SelectMode u 1; sleep 1.5; amixer -q -c0 cset name='CDC_IF TX7 MUX' ZERO
pacat --record --raw -d "$(pactl list short sources | grep -o '\S*Voice_Call\S*source')" >/dev/null & K=$!
pacat --raw -d "$(pactl list short sinks | grep -o '\S*Voice_Call\S*sink')" < /dev/zero & P=$!
python3 - <<'P' &
import ctypes as c, time
a = c.CDLL("libasound.so.2")
for s in (0, 1):  # like q6voiced: open and prepare, no data
    h = c.c_void_p(); a.snd_pcm_open(c.byref(h), b"hw:0,6", s, 0); a.snd_pcm_set_params(h, 2, 3, 1, 8000, 0, 500000); a.snd_pcm_prepare(h)
time.sleep(16)
P
sleep 3; echo "spk: call-speaker test" | sudo tee /dev/kmsg >/dev/null
show ear; c EnableSpeaker b true; sleep 2; show speaker
pactl set-sink-volume "$(pactl list short sinks | grep -o '\S*Voice_Call\S*sink')" 30%; sleep 1; show "slider 30"
c EnableSpeaker b false; sleep 1.5; show ear; c EnableSpeaker b true; sleep 1.5; show speaker
pactl set-sink-volume "$(pactl list short sinks | grep -o '\S*Voice_Call\S*sink')" 60%; sleep 1; c EnableSpeaker b false; sleep 1.5; show ear
sudo dmesg | sed -n '/spk: call-speaker test/,$p' | grep -E 'q6voice|DSP sub|rror|timed|Port Closed|underflow' | grep -vE 'audit|handle|: 0$' | sed 's/remoteproc.*dais: //' | cut -c1-110 | tail -20
