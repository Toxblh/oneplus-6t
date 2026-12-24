#!/bin/sh
# Запускать root после установки или обновления пакетов niti: чтобы они не меняли phosh и GNOME.
set -e
install -Dm644 "$(dirname "$0")/only-niti.conf" /etc/systemd/user/niti-phoned.service.d/op6t.conf
install -Dm644 "$(dirname "$0")/niri-service.conf" /etc/systemd/user/niri.service.d/op6t.conf
# тема и значки только для сеанса niri, а не для всех
sed -i 's/^\[org.gnome.desktop.interface\]$/[org.gnome.desktop.interface:niri]/' /usr/share/glib-2.0/schemas/90-niti-phone.gschema.override
glib-compile-schemas /usr/share/glib-2.0/schemas
# у niti свои звонки и сообщения, вторые экземпляры звенели бы вместе с ними
for f in org.gnome.Calls-daemon sm.puri.Chatty-daemon org.kop316.antispam-daemon mobi.phosh.PhoshTour-first-login; do
  runuser -u niti -- sh -c 'mkdir -p ~niti/.config/autostart; printf "[Desktop Entry]\nType=Application\nName=off\nHidden=true\n" > ~niti/.config/autostart/$0.desktop' $f
done
systemctl disable seni.service niti-boost-perms.service niti-phone-flatpaks.service 2>/dev/null || true
systemctl is-enabled phrog seni.service niti-boost-perms.service niti-phone-flatpaks.service || true
