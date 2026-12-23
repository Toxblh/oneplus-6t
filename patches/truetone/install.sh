#!/bin/sh
# install.sh [undo]: on the phone, needs gcc, gio-2.0 headers and ../motion/see.py installed
set -eu
B=/usr/local/bin/op6t-truetone
L=/usr/local/lib/op6t-truetone
U=/etc/systemd/user
C=$U/org.gnome.SettingsDaemon.Color.service.d
T=/usr/lib64/tuner/plugins
if [ "${1:-}" = undo ]; then
	systemctl --user stop op6t-truetone.service || :
	sudo systemctl --global disable op6t-truetone.service
	sudo rm -f $B $L/gsd-color-notify.so $U/op6t-truetone.service $C/op6t-truetone.conf $T/op6t_truetone.py $T/op6t_truetone.plugin
	sudo rmdir $L $C 2>/dev/null || :
	rm -f ~/.config/op6t-truetone-off
	systemctl --user daemon-reload
	exit
fi
cd "$(dirname "$0")"
python3 op6t-truetone --selftest
so=$(mktemp)
trap 'rm -f "$so"' EXIT
gcc -shared -fPIC -O2 -Wall -o "$so" gsd-color-notify.c $(pkg-config --cflags --libs gio-2.0)
sudo install -D -m755 "$so" $L/gsd-color-notify.so
sudo install -m755 op6t-truetone $B
sudo install -D -m644 gsd-color.conf $C/op6t-truetone.conf
sudo install -m644 op6t-truetone.service $U/
sudo install -m644 op6t_truetone.py op6t_truetone.plugin $T/
sudo systemctl --global enable op6t-truetone.service
systemctl --user daemon-reload
echo "Works from the next login: gsd-color must start with the library."
