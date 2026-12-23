#!/bin/sh
# Настройки и служба на телефоне, от пользователя (не root): install.sh [uninstall]
# Ядро и dtb сюда не входят, они в ../kernel-op6t2.
set -eu
cd "$(dirname "$0")"
BT=/etc/bluetooth/main.conf
WP=/etc/wireplumber/wireplumber.conf.d/60-bt-calls.conf
# «offload codecs»: без него ядро не даёт выбрать путь SCO мимо HCI. bluetoothd читает при запуске
UUID=a6695ace-ee7f-4fb9-881a-5fac66c629af
[ "$(id -u)" != 0 ] || { echo "запускать от пользователя, sudo вызывается внутри" >&2; exit 1; }

if [ "${1:-}" = uninstall ]; then
	systemctl --user disable --now bt-call.service mpris-proxy.service || :
	sudo rm -f "$WP" /usr/local/bin/bt-call /etc/systemd/user/bt-call.service /usr/local/share/applications/bt-call.desktop
	sudo sed -i "/^KernelExperimental = $UUID\$/d" "$BT"
	systemctl --user daemon-reload
	exit
fi
if ! grep -q "^KernelExperimental" "$BT"; then
	sudo cp -n "$BT" "$BT.before-bt-headset"
	sudo sed -i "s/^\[General\]\$/&\nKernelExperimental = $UUID/" "$BT"
fi
grep -q "^KernelExperimental.*$UUID" "$BT" || { echo "KernelExperimental уже задан, допишите $UUID" >&2; exit 1; }
sudo install -Dm644 60-bt-calls.conf "$WP"
sudo install -Dm755 bt-call /usr/local/bin/bt-call
sudo install -Dm644 bt-call.service /etc/systemd/user/bt-call.service
sudo install -Dm644 bt-call.desktop /usr/local/share/applications/bt-call.desktop
# кнопки и название песни на гарнитуре: sudo apt-get install bluez-mpris-proxy
systemctl --user daemon-reload
systemctl --user enable --now bt-call.service mpris-proxy.service
