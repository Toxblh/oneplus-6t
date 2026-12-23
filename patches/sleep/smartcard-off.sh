#!/bin/sh
# gsd-smartcard polls for smart card readers 10 times a second, screen on or off. From the next login. Undo: smartcard-off.sh undo
for u in service target; do f=/etc/systemd/user/org.gnome.SettingsDaemon.Smartcard.$u
	[ "${1:-}" = undo ] && rm -f $f || ln -sfn /dev/null $f; done
