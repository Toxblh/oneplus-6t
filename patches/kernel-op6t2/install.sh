#!/bin/sh
# Ядро op6t2 рядом с нынешним, на телефоне от root, из распакованного архива.
#   install.sh install    модули, vmlinuz, dtb, initrd и отдельные пункты op6t2 и op6t2-nobt; основной пункт не меняется
#   install.sh try        грузить op6t2 по умолчанию ОДИН раз (вернёт служба op6t2-oneshot, когда поднимется система)
#   install.sh keep       грузить op6t2 по умолчанию всегда
#   install.sh default    вернуть основным прежний пункт linux
#   install.sh uninstall  убрать всё (не из-под самого op6t2)
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
R=${ROOT:-}	# для проверки на поддельном дереве
V=7.1.0-qualcomm-sdm845-alt1.rc1.op6t2
X=$R/boot/extlinux/extlinux.conf
M=$R/lib/modules/$V
D=$R/boot/devicetree
U=$R/etc/systemd/system/op6t2-oneshot.service
die() { echo "$*" >&2; exit 1; }
unit() { [ -n "$R" ] || systemctl "$@"; }
# extlinux.conf меняем только целиком: обрыв записи оставил бы телефон без меню
edit() { sed "$@" "$X" > "$X.new"; [ -s "$X.new" ]; chmod --reference="$X" "$X.new"; sync; mv "$X.new" "$X"; sync; }
label() { printf '\nlabel %s\n\tkernel ../vmlinuz-%s\n\tinitrd ../initrd-%s.img\n\tfdtdir ../devicetree/%s\n\tappend %s\n\n' "$1" "$V" "$V" "$2" "$A"; }
rmfiles() {
	rm -rf "$M" "$D/$V" "$D/$V-nobt"
	rm -f "$R/boot/vmlinuz-$V" "$R/boot/config-$V" "$R/boot/System.map-$V" "$R/boot/initrd-$V.img"
}
[ -n "$R" ] || [ "$(id -u)" = 0 ] || die "нужен root"

case "${1:-}" in
install)
	[ -n "$R" ] || grep -q 'oneplus,fajita' /proc/device-tree/compatible || die "это не OnePlus 6T"
	[ ! -e "$M" ] && ! grep -q '^label op6t2' "$X" || die "op6t2 уже стоит, сначала uninstall"
	grep -q '^default linux$' "$X" || die "в extlinux.conf не 'default linux', посмотрите глазами"
	A=$(sed -n '/^label linux$/,/^$/s/^[[:space:]]*append //p' "$X")
	[ -n "$A" ] || die "не нашёл append у label linux"
	A="$A reboot=panic_warm pstore.kmsg_bytes=131072"	# журнал паники переживает сброс, см. ../crashlog
	(cd "$HERE" && sha256sum --quiet -c SHA256SUMS) || die "файлы архива повреждены"
	need=$(($(du -sk "$HERE/lib" | cut -f1) + 50000))
	[ "$(df -Pk "$R/lib/modules" | awk 'END{print $4}')" -gt "$need" ] || die "мало места для модулей"
	[ "$(df -Pk "$R/boot" | awk 'END{print $4}')" -gt 150000 ] || die "в /boot нужно 150 МБ"

	trap 'rmfiles; echo "ОШИБКА: всё убрано, extlinux.conf не тронут" >&2' EXIT
	cp -r "$HERE/lib/modules/$V" "$R/lib/modules/"
	cp "$HERE"/boot/*-"$V" "$R/boot/"
	mkdir -p "$D"; cp -r "$HERE/boot/devicetree/." "$D/"
	[ -n "$R" ] || chown -R root:root "$M" "$D/$V" "$D/$V-nobt" "$R/boot/"*-"$V"
	/sbin/depmod -b "$R/" "$V"
	${MAKE_INITRD:-make-initrd -k} "$V"
	new=$(stat -c %s "$R/boot/initrd-$V.img")
	old=$(sed -n '/^label linux$/,/^$/s/^[[:space:]]*initrd //p' "$X")
	old=$(stat -Lc %s "$R/boot/extlinux/$old")
	[ "$new" -gt $((old / 2)) ] || die "initrd $new байт против $old у нынешнего ядра: не похоже на рабочий"
	sync
	trap - EXIT

	cp -p "$X" "$X.before-op6t2"
	{ cat "$X"; label op6t2 "$V"; label op6t2-nobt "$V-nobt"; } > "$X.new"
	chmod --reference="$X" "$X.new"; sync; mv "$X.new" "$X"; sync
	echo "готово. Перезагрузить и выбрать op6t2 в меню загрузки, либо: install.sh try и перезагрузка" ;;
try)
	grep -q '^label op6t2$' "$X" || die "сначала install"
	cat > "$U" <<EOF
[Unit]
Description=Boot op6t2 by default only once
DefaultDependencies=no
After=systemd-remount-fs.service
Before=systemd-udev-trigger.service

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'sed "s/^default op6t2\$\$/default linux/" $X > $X.new && [ -s $X.new ] && mv $X.new $X; sync'

[Install]
WantedBy=sysinit.target
EOF
	unit daemon-reload; unit enable op6t2-oneshot.service
	edit 's/^default linux$/default op6t2/' ;;
keep)
	grep -q '^label op6t2$' "$X" || die "сначала install"
	[ ! -e "$U" ] || { unit disable op6t2-oneshot.service; rm -f "$U"; }
	edit 's/^default linux$/default op6t2/' ;;
default)
	edit 's/^default op6t2$/default linux/' ;;
uninstall)
	[ -n "$R" ] || [ "$(uname -r)" != "$V" ] || die "сейчас работает op6t2: загрузите прежнее ядро"
	edit 's/^default op6t2$/default linux/'
	edit '/^label op6t2\(-nobt\)\?$/,/^$/d'
	[ ! -e "$U" ] || { unit disable op6t2-oneshot.service; rm -f "$U"; unit daemon-reload; }
	rmfiles; sync
	echo "убрано" ;;
*) sed -n '2,7p' "$0"; exit 1 ;;
esac
