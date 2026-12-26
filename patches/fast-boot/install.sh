#!/bin/sh
# Быстрая загрузка (на телефоне, от root). Аргумент: имя пользователя. Откат: install.sh undo
set -eu
D=/etc/systemd/system; C=/etc/phrog/greetd-config.toml
if [ "${1:?имя пользователя или undo}" = undo ]; then
	rm -f $D/systemd-user-sessions.service; [ -f $C.before-fast ] && mv $C.before-fast $C
	systemctl daemon-reload; exit 0
fi
id "$1" >/dev/null
# вход ждал network.target, а тот модем: 4,5 с
sed 's/ network\.target//' /usr/lib/systemd/system/systemd-user-sessions.service > $D/systemd-user-sessions.service
# сеанс сразу под экраном блокировки; экран входа остаётся после выхода из сеанса
[ -f $C.before-fast ] || cp $C $C.before-fast
grep -q '^\[initial_session\]' $C || cat >> $C <<X

[initial_session]
command = "env XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=Phosh:GNOME XDG_SESSION_DESKTOP=phosh systemd-cat phosh-session"
user = "$1"
X
systemctl daemon-reload
