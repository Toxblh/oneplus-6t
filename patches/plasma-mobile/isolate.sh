#!/bin/sh
# Root, один раз после установки Plasma Mobile. Службы KDE не попадают в phosh и GNOME, а службы phosh в KDE.
# Накладки systemd и копии в /usr/local переживают обновление пакетов.
set -e
D=/etc/systemd/user
drop() { # юнит, оболочка разрешена (KDE) или запрещена (!KDE)
  mkdir -p "$D/$1.d"
  case $2 in KDE) t='*:KDE:*) exit 0;; *) exit 1';; *) t='*:KDE:*) exit 1;; *) exit 0';; esac
  printf '[Service]\nExecCondition=/bin/sh -c '"'"'case ":$XDG_CURRENT_DESKTOP:" in %s;; esac'"'"'\n' "$t" > "$D/$1.d/10-plasma-mobile.conf"
}
# Звонки, модем и SMS от KDE: в пакете они без OnlyShowIn и перехватывали бы вызовы у «Звонков» и Chatty.
# gnome-session запускает автозапуск мимо systemd, поэтому правятся сами файлы; копия у пользователя переживает обновление.
U=${1:-toxblh}; H=$(getent passwd "$U" | cut -d: -f6)
install -d -o "$U" -g "$U" "$H/.config/autostart"
for a in org.kde.telephony.daemon org.kde.modem.daemon org.kde.spacebar.daemon; do
  f=/etc/xdg/autostart/$a.desktop
  grep -q '^OnlyShowIn=KDE;' "$f" || sed -i '0,/^\[Desktop Entry\]/s//[Desktop Entry]\nOnlyShowIn=KDE;/' "$f"
  install -o "$U" -g "$U" -m644 "$f" "$H/.config/autostart/$a.desktop"
done
# эти в phosh идут от gnome-session, в KDE от systemd: там их и останавливает накладка
for a in 'org.gnome.Calls\x2ddaemon' 'sm.puri.Chatty\x2ddaemon' 'org.kop316.antispam\x2ddaemon' 'mobi.phosh.PhoshTour\x2dfirst\x2dlogin'; do drop "app-$a@autostart.service" '!KDE'; done
for u in calls-daemon sm.puri.Chatty-daemon op6t-aod fp-spot op6t-truetone; do drop "$u.service" '!KDE'; done
# программы KDE видны только в KDE
for a in org.kde.mobile.plasmasettings org.kde.plasma.dialer org.kde.spacebar; do
  sed '/^OnlyShowIn=/d; 0,/^\[Desktop Entry\]/s//[Desktop Entry]\nOnlyShowIn=KDE;/' "/usr/share/applications/$a.desktop" > "/usr/local/share/applications/$a.desktop"
done
# без этого ссылки sms: в phosh забирает Spacebar
printf '[Default Applications]\nx-scheme-handler/sms=sm.puri.Chatty.desktop\nx-scheme-handler/tel=org.gnome.Calls.desktop\n' > /etc/xdg/phosh-mimeapps.list
update-desktop-database /usr/local/share/applications
# мастер первой настройки: страница сотовой сети сама себе меняет переключатель и переподключает интернет по два раза в секунду
Q=/usr/share/plasma/mobileinitialstart/org.kde.plasma.mobileinitialstart.cellular/contents/ui/main.qml
sed -i '/FormRadioDelegate/,/trailing:/s/onCheckedChanged:/onClicked:/' "$Q"
# и сам мастер не показывать: правка выше на экране не проверена
runuser -u "$U" -- sh -c 'grep -qs wizardRun ~/.config/plasmamobilerc || printf "\n[InitialStart]\nwizardRun=true\n" >> ~/.config/plasmamobilerc'
# xinitrc (зависимость kwin-x11) приносит второй запуск экрана входа
systemctl mask dm.service prefdm.service
test "$(readlink /etc/systemd/system/display-manager.service)" = /usr/lib/systemd/system/phrog.service
echo ok
