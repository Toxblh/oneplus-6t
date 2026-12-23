#!/bin/sh
# Поставить собранное build.sh, на телефоне от root. Действует после перезагрузки.
#   install.sh install КАТАЛОГ_СБОРКИ   модули, настройки, пункт загрузки bt-headset
#   install.sh try                      следующая загрузка с новым dtb, один раз
#   install.sh keep                     грузиться с новым dtb всегда
#   install.sh uninstall                вернуть как было (тоже нужна перезагрузка)
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
R=${ROOT:-}	# для проверки на поддельном дереве
V=${KVER:-$(uname -r)}
L=bt-headset
X=$R/boot/extlinux/extlinux.conf
M=$R/lib/modules/$V/updates
S=$R/var/lib/$L
U=$R/etc/systemd/system/$L-oneshot.service
WP=$R/etc/wireplumber/wireplumber.conf.d/60-bt-hfp-offload.conf
BT=$R/etc/bluetooth/main.conf
UUID=a6695ace-ee7f-4fb9-881a-5fac66c629af
[ -n "$R" ] || [ "$(id -u)" = 0 ] || { echo "нужен root" >&2; exit 1; }
unit() { [ -n "$R" ] || systemctl "$@"; }
# extlinux.conf меняем только целиком: обрыв записи оставил бы телефон без меню
edit() { sed "$@" "$X" > "$X.new"; [ -s "$X.new" ]; chmod --reference="$X" "$X.new"; sync; mv "$X.new" "$X"; sync; }
unlabel() { edit "/^label $L\$/,/^\$/d"; }

case "${1:-}" in
install)
	B=$(cd "$2" && pwd)
	[ ! -e "$S" ] || { echo "уже стоит, сначала uninstall" >&2; exit 1; }
	grep -q '^default linux$' "$X" || { echo "в extlinux.conf не 'default linux'" >&2; exit 1; }
	# новый DT другой сборки ядра не подсовываем
	/sbin/modinfo -F vermagic "$B/modules/q6voice.ko" | grep -q "^$V " || { echo "сборка не для $V" >&2; exit 1; }
	A=$(sed -n '/^label linux$/,/^$/s/^[[:space:]]*append //p' "$X")
	[ -n "$A" ] || { echo "не нашёл append у label linux" >&2; exit 1; }
	! grep -q '^KernelExperimental' "$BT" || { echo "KernelExperimental уже задан, допишите $UUID" >&2; exit 1; }
	for m in "$B"/modules/*.ko; do
		find "$M" -name "${m##*/}*" ! -path "$M/q6echo/*" | grep . &&
			{ echo "такой модуль уже есть в updates, соберите общий и уберите старый" >&2; exit 1; }
	done
	mkdir -p "$S"
	# модуль с одним именем в двух каталогах updates: depmod взял бы любой
	[ ! -d "$M/q6echo" ] || mv "$M/q6echo" "$S/q6echo"
	mkdir -p "$M/$L"
	for m in "$B"/modules/*.ko; do strip --strip-debug -o "$M/$L/${m##*/}" "$m"; done
	/sbin/depmod -b "$R/" "$V"

	mkdir -p "$R/boot/devicetree/$V-bt/qcom"
	cp "$B/sdm845-oneplus-fajita.dtb" "$R/boot/devicetree/$V-bt/qcom/"
	cp "$X" "$S/extlinux.conf"
	{ cat "$X"; printf '\nlabel %s\n\tkernel ../vmlinuz-%s\n\tinitrd ../initrd-%s.img\n\tfdtdir ../devicetree/%s-bt\n\tappend %s\n\n' \
		"$L" "$V" "$V" "$V" "$A"; } > "$X.new"
	chmod --reference="$X" "$X.new"; mv "$X.new" "$X"

	mkdir -p "${WP%/*}" "${U%/*}" "$R/usr/local/bin"
	install -m644 "$HERE/60-bt-hfp-offload.conf" "$WP"
	install -m755 "$HERE/bt-call" "$R/usr/local/bin/bt-call"
	cp "$BT" "$S/main.conf"
	sed -i "s/^\[General\]\$/&\nKernelExperimental = $UUID/" "$BT"
	# до загрузки модулей вернуть обычный пункт: если новый dtb уронит телефон, следующая загрузка обычная
	cat > "$U" <<EOF
[Unit]
Description=Boot the $L entry only once
DefaultDependencies=no
After=systemd-remount-fs.service
Before=systemd-udev-trigger.service

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'sed "s/^default $L\$\$/default linux/" $X > $X.new && [ -s $X.new ] && mv $X.new $X; sync'

[Install]
WantedBy=sysinit.target
EOF
	unit daemon-reload; unit enable $L-oneshot.service
	sync
	echo "готово, дальше: install.sh try и перезагрузка" ;;
try)
	grep -q "^label $L\$" "$X" || { echo "сначала install" >&2; exit 1; }
	unit is-enabled $L-oneshot.service
	edit "s/^default linux\$/default $L/" ;;
keep)
	unit disable $L-oneshot.service
	edit "s/^default linux\$/default $L/" ;;
uninstall)
	[ -d "$S" ] || { echo "не стоит" >&2; exit 1; }
	edit "s/^default $L\$/default linux/"
	unlabel
	unit disable $L-oneshot.service || :
	rm -rf "$M/$L" "$R/boot/devicetree/$V-bt"
	[ ! -d "$S/q6echo" ] || mv "$S/q6echo" "$M/q6echo"
	/sbin/depmod -b "$R/" "$V"
	sed -i "/^KernelExperimental = $UUID\$/d" "$BT"
	rm -f "$WP" "$U" "$R/usr/local/bin/bt-call"
	rm -rf "$S"
	unit daemon-reload
	sync
	echo "готово, перезагрузите" ;;
*) sed -n '2,7p' "$0"; exit 1 ;;
esac
