#!/bin/sh
# on the phone, from this folder; "install.sh remove" takes it away, the profile stays in ~/.local/share/op6t-webapps
set -e
if [ "$1" = remove ]; then
	systemctl --user disable --now op6t-webapps.service || :
	sudo rm -rf /usr/local/share/op6t-webapps /usr/local/bin/op6t-webapps /etc/systemd/user/op6t-webapps.service /usr/share/applications/ru.toxblh.WebApps.desktop /etc/geoclue/conf.d/90-op6t.conf
else
	sudo install -Dm755 op6t-webapps /usr/local/bin/op6t-webapps
	sudo install -Dm644 -t /usr/local/share/op6t-webapps/ios ios/*
	sudo install -Dm644 op6t-webapps.service /etc/systemd/user/op6t-webapps.service
	sudo install -Dm644 geoclue-no-ip.conf /etc/geoclue/conf.d/90-op6t.conf	# read when geoclue starts
	sudo install -Dm644 ru.toxblh.WebApps.desktop /usr/share/applications/ru.toxblh.WebApps.desktop
fi
systemctl --user daemon-reload
