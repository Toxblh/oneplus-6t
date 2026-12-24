#!/bin/bash
# Проверка без экрана, от пользователя niti: phoc (headless) > niri (winit) > оболочка. Снимки и расход в /tmp/niti-test.
O=/tmp/niti-test; mkdir -p $O; cd $O; export LANG=ru_RU.UTF-8
printf '[core]\nxwayland=false\n[output:HEADLESS-1]\nmode=1080x2340\nscale=1\n' > phoc.ini
G='gsettings set sm.puri.phoc auto-maximize true'; $G
WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 phoc -C phoc.ini -S > phoc.log 2>&1 & H=$!
sleep 3; host=$(ls $XDG_RUNTIME_DIR | grep -m1 '^wayland-[0-9]*$'); echo "host $host"
sed -e '/^spawn-at-startup/d' -e 's/output "DSI-1"/output "winit"/' /etc/niri/config.kdl > n.kdl
export XDG_CURRENT_DESKTOP=niri NITI_PHONE=1 GSK_RENDERER=gl GDK_DISABLE=vulkan
WAYLAND_DISPLAY=$host ${NIRI:-/usr/local/bin/niri} -c n.kdl > niri.log 2>&1 & N=$!
sleep 4; export NIRI_SOCKET=$(ls $XDG_RUNTIME_DIR/niri*.sock | head -1) WAYLAND_DISPLAY=$(ls $XDG_RUNTIME_DIR | grep '^wayland-[0-9]*$' | grep -v "^$host$" | head -1)
echo "niri $NIRI_SOCKET $WAYLAND_DISPLAY"
dbus-update-activation-environment --systemd WAYLAND_DISPLAY XDG_CURRENT_DESKTOP NIRI_SOCKET NITI_PHONE GSK_RENDERER GDK_DISABLE
# как niri.service: без этой цели портал не запускается, и GTK ждёт его 25 с. Звонки не трогаем: они у основного сеанса
systemctl --user mask --runtime --quiet niti-phoned.service
systemd-run --user --quiet --collect --unit=niti-target -p BindsTo=graphical-session.target -p Before=graphical-session.target sleep 60
swaybg -i /usr/share/backgrounds/niti/phone-orbits.svg -m fill > bg.log 2>&1 &
for p in niti-keyboard niti "niti-phone-volume --background" niti-phone-home niti-phone-bar; do $p > ${p%% *}.log 2>&1 & done
sleep 14; niri msg outputs | grep -iE "mode|scale|logical"; grim home.png; echo "home $?"
declare -A a; t(){ awk '{print $14+$15}' /proc/$1/stat; }
for p in $H $N $(pgrep -u niti -f '^(/usr/bin/)?(niti|swaybg)'); do [ -r /proc/$p/stat ] && a[$p]=$(t $p); done; sleep ${IDLE:-15}
for p in ${!a[@]}; do [ -d /proc/$p ] && echo "$(cat /proc/$p/comm) cpu $(( ($(t $p)-${a[$p]})*100/1500 ))% $(awk '/^Rss/{print int($2/1024)}' /proc/$p/smaps_rollup) MB" || echo "$p died"; done
niti --list-windows | head -20; niti --open-window QuickCenter; sleep 3; grim shade.png
niri msg action toggle-overview; sleep 2; grim overview.png
grep -h "portal" *.log | tail -2
# замок: PIN приходит на stdin, wtype нужен в PATH
if [ "$1" = lock ]; then
  read -r PIN
  echo "$PIN" | seni-unlock-helper niti; echo "сверка верного: $?"
  echo 000000 | seni-unlock-helper niti; echo "сверка неверного: $?"
  seni-lockscreen -f; sleep 2; grim lock.png
  k() { wtype "$1"; wtype -k Return; sleep 4; pgrep -x -u niti seni-lockscreen > /dev/null && echo "закрыт" || echo "открыт"; }
  echo "неверный PIN: $(k 000000)"; grim lock2.png
  echo "верный PIN: $(k "$PIN")"; grim unlocked.png
fi
kill $N; sleep 1; kill $H
