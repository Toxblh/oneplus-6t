# voice path without a call: earpiece -> loudspeaker -> earpiece on the run; the mic is cut in the codec
export XDG_RUNTIME_DIR=/run/user/1000; C=alsa_card.platform-sound; D='module q6voice_common %s; module q6voice %s; module q6cvp %s; module q6mvm %s'
mmcli -m any --voice-list-calls | grep -q 'No calls' || { echo call; exit 3; }
echo spk | sudo tee /sys/power/wake_lock >/dev/null
prof(){ pactl set-card-profile $C "$1" || echo "PROFILE FAILED $1"; amixer -q -c0 cset name='CDC_IF TX7 MUX' ZERO; echo "spk: $2" | sudo tee /dev/kmsg >/dev/null; }
end(){ pactl set-card-profile $C HiFi; echo "$D" | sed 's/%s/-p/g' | sudo tee /sys/kernel/debug/dynamic_debug/control >/dev/null; echo spk | sudo tee /sys/power/wake_unlock >/dev/null; }
trap end EXIT
amixer -c0 contents > /tmp/mix.a
echo "$D" | sed 's/%s/+p/g' | sudo tee /sys/kernel/debug/dynamic_debug/control >/dev/null
prof "Voice Call (Earpiece0dB, Mic)" "start, earpiece"; sleep 1
python3 - <<'P' &
import ctypes as c,time
a=c.CDLL("libasound.so.2")
for s in (0,1):  # like q6voiced: open and prepare, no data
    h=c.c_void_p(); r=a.snd_pcm_open(c.byref(h),b"hw:0,6",s,0); p=a.snd_pcm_set_params(h,2,3,1,8000,0,500000); print("pcm",s,r,p,a.snd_pcm_prepare(h),flush=True)
time.sleep(16)
P
sleep 3; prof "Voice Call (Mic, Speaker)" "to the loudspeaker"; sleep 3
amixer -q -c0 cset name='mono Profile' MUSIC_48000; prof "Voice Call (Earpiece0dB, Mic)" "back to the earpiece"; sleep 2; prof "Voice Call (Mic, Speaker)" "to the loudspeaker again"; sleep 2; amixer -q -c0 cset name='mono Profile' MUSIC_48000; prof "Voice Call (Earpiece0dB, Mic)" "back to the earpiece"; sleep 2
wait %1; echo "spk: stopped" | sudo tee /dev/kmsg >/dev/null
end; trap - EXIT; sleep 1
amixer -c0 contents > /tmp/mix.b; echo "mixer lines changed: $(diff /tmp/mix.a /tmp/mix.b | grep -c '^>')"; diff /tmp/mix.a /tmp/mix.b | head
sudo dmesg | sed -n '/spk: start, earpiece/,$p' | grep -E 'spk: |q6voice|status: 0x0*[1-9a-f]|rror|fail|timed|not loaded|refus|tfa_dev_start' | grep -vE 'audit|slim|: 0$' | sed 's/remoteproc.*dais: //' | cut -c1-150 | tail -80
cat /sys/class/remoteproc/*/state | tr '\n' ' '; pactl list cards | grep Active; cat /sys/power/wake_lock; rm /tmp/mix.a /tmp/mix.b
