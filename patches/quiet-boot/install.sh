#!/bin/sh
# Тихая и неяркая перезагрузка (на телефоне, от root). Откат: удалить созданные здесь файлы, systemctl daemon-reload.
set -eu
put() { mkdir -p "$(dirname "$1")"; cat > "$1"; }

# gnome-session-init-worker не выходит по SIGTERM: выключение ждало его 45 с с горящим логотипом
put /etc/systemd/system/session-.scope.d/op6t.conf <<X
[Scope]
TimeoutStopSec=3
X
# изредка так же ждали датчики
put /etc/systemd/system/iio-sensor-proxy.service.d/op6t-stop.conf <<X
[Service]
TimeoutStopSec=3
X
# логотип при выключении: та же яркость, что была, но не выше 30 %
put /usr/local/sbin/op6t-dim <<'X'
#!/bin/sh
cd /sys/class/backlight/ae94000.dsi.0 || exit 0
b=$(cat brightness); echo "яркость $b, hbm $(cat device/hbm 2>/dev/null)"
echo 0 > device/hbm 2>/dev/null
[ "$b" -le 307 ] || echo 307 > brightness
X
chmod 755 /usr/local/sbin/op6t-dim
for u in reboot poweroff halt kexec; do
	put /etc/systemd/system/plymouth-$u.service.d/op6t-dim.conf <<X
[Service]
ExecStartPre=-/usr/local/sbin/op6t-dim
X
done
# при включении: прежняя яркость, но не темнее 20 % (часы на тёмном экране оставляют 1 %)
put /etc/udev/rules.d/90-op6t-backlight.rules <<X
SUBSYSTEM=="backlight", KERNEL=="ae94000.dsi.0", ENV{ID_BACKLIGHT_CLAMP}="20%%"
X
# экран входа: без автояркости, она тянула вверх
O=/usr/share/glib-2.0/schemas/20_op6t-gnome.gschema.override
grep -q ":Phrog" $O 2>/dev/null || printf '\n[org.gnome.settings-daemon.plugins.power:Phrog]\nambient-enabled=false\n' >> $O
glib-compile-schemas /usr/share/glib-2.0/schemas
systemctl daemon-reload; udevadm control --reload; udevadm trigger -s backlight
# «тёплая» перезагрузка: без повторного запуска всего железа, около 17 с вместо 60 (вместе с правками выше)
put /etc/tmpfiles.d/op6t-warm-reboot.conf <<X
w /sys/kernel/reboot/mode - - - - warm
X
systemd-tmpfiles --create /etc/tmpfiles.d/op6t-warm-reboot.conf
