# On the phone, with op6t-aod in ~/agent-aod: flock /tmp/op6t.lock bash live-test.sh (about 2 min, screen off and locked)
cat /sys/class/drm/card0-DSI-1/dpms | grep -q Off || { echo screen in use; exit; }
export XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-0
cd ~/agent-aod; B=/sys/class/power_supply/bq27411-0
p() { cat /sys/class/drm/card0-DSI-1/dpms; }
avg() { n=0; s=0; while [ $n -lt $1 ]; do s=$((s + $(cat $B/current_now))); n=$((n+1)); sleep 1; done; echo "$2 $(p) lp=$(cat /sys/class/backlight/ae94000.dsi.0/device/aod 2>/dev/null) avg=$((s/n/1000)) mA load=$(cut -d' ' -f1 /proc/loadavg) bl=$(cat /sys/class/backlight/*/brightness)"; }
run() { systemctl --user reset-failed aodtest 2>/dev/null; systemd-run -q --user --unit=aodtest -E WAYLAND_DISPLAY=wayland-0 -E AOD_OFF= -E AOD_PANEL_LP=$1 python3 $HOME/agent-aod/op6t-aod; }
stop() { systemctl --user stop aodtest; sleep 1; echo "after stop: $(p)"; }
D=$(date '+%F %T'); cat $B/status
avg 12 off
run 0; sleep 6; grim /tmp/aod.png; busctl --user list | grep ru.op6t
gdbus call --session -d org.freedesktop.Notifications -o /org/freedesktop/Notifications -m org.freedesktop.Notifications.Notify Chatty 0 "" "AOD test" "x" "[]" '{"desktop-entry": <"sm.puri.Chatty">}' 5000
sleep 2; grim /tmp/aod2.png; echo "after notification: $(p)"; systemctl --user is-active aodtest
sleep 2; avg 15 clock; stop
sudo chmod 666 /sys/class/backlight/ae94000.dsi.0/device/aod
run 10; sleep 8; avg 15 lp10; stop; cat /sys/class/backlight/ae94000.dsi.0/device/aod
avg 10 off
run 10; sleep 4; echo "key:"; sudo python3 - <<'P'
import importlib.machinery,importlib.util,time
l=importlib.machinery.SourceFileLoader("d","/usr/local/bin/dt2w");m=importlib.util.module_from_spec(importlib.util.spec_from_loader("d",l));l.exec_module(m)
fd=m.make_uinput();time.sleep(1);m.wake(fd);time.sleep(0.5)
P
sleep 1.5; echo "$(p) lp=$(cat /sys/class/backlight/ae94000.dsi.0/device/aod)"; grim /tmp/aod3.png
gdbus call --session -d org.gnome.ScreenSaver -o /org/gnome/ScreenSaver -m org.gnome.ScreenSaver.SetActive true
sleep 3; echo "blanked by phosh: $(p) lp=$(cat /sys/class/backlight/ae94000.dsi.0/device/aod)"; grim /tmp/aod4.png
stop; journalctl --user -u aodtest -o short-precise --since "$D" | grep -v "Started\|Stopp"
sudo dmesg | grep -iE "dpu|dsi|panel|aod" | tail -5
