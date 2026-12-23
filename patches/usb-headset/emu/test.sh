cd ~/agent-usb-headset/emu
mmcli -m any --voice-list-calls | grep -q "No calls" || { echo CALL; exit 1; }
st() { echo "== $1: default sink $(pactl get-default-sink) / source $(pactl get-default-source) vol $(wpctl get-volume @DEFAULT_AUDIO_SINK@)"; }
st before
sudo ./emu.sh start || exit 1; sleep 6
st plugged
cat /proc/asound/cards; lsusb; pactl list cards | grep -A3 "usb" | grep -i "name\|Active" 
pactl list sinks short; grep -A4 'Name=.*Emul' /proc/bus/input/devices | grep "Name\|Handlers"
sudo ./emu.sh key 1; sleep 1; st volup; sudo ./emu.sh key 2; sleep 1; st voldown
pactl get-default-sink | grep -q usb && timeout 4 pw-play --target @DEFAULT_AUDIO_SINK@ /usr/share/sounds/freedesktop/stereo/bell.oga; echo play $?
sudo ./emu.sh stop; sleep 4
st unplugged
lsmod | grep "dummy\|f_uac1"; cat /sys/kernel/config/usb_gadget/*/UDC; ls /sys/class/udc
journalctl -k --since -40s --no-pager | grep -v audit | grep -v "tfa98\|dt2w" | tail -30
