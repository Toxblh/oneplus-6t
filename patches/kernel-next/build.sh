#!/bin/bash
# Ядро op6t2 на ноутбуке x86_64. Стадии: prep patch build pack (по умолчанию все).
#   prep   дерево ALT из двух SRPM Sisyphus, на него series
#   patch  op6t2.patch и SOURCES для сборки пакета (для телефона)
#   build  Image, модули, dtb и второй dtb с bt-headset/0005
#   pack   архив с install.sh
# В $W/dl: kernel-image-qualcomm-sdm845-7.1.0-alt1.rc1.src.rpm и kernel-source-7.0-0-alt1.src.rpm.
set -euo pipefail
H=$(cd "$(dirname "$0")" && pwd)
P=$(dirname "$H")
W=${W:-$HOME/.cache/op6t-work/kernel-op6t2}
V=7.1.0-qualcomm-sdm845-alt1.rc1.op6t2
BT=$P/bt-headset/0005-arm64-dts-sdm845-oneplus-bt-sco.patch
DTB=arch/arm64/boot/dts/qcom/sdm845-oneplus-fajita.dtb
# git лежит отдельно от дерева: рядом с .git ядро дописало бы хеш в версию
g() { GIT_DIR=$W/lgit GIT_WORK_TREE=$W/linux git -C "$W/linux" "$@"; }
ctr() {
	mkdir -p "$W/tmp"
	TMPDIR=$W/tmp nice -n19 podman run --rm -i --network=none --memory=5g --memory-swap=7g --cpus="${J:-7}" \
		--security-opt label=disable -v "$W:$W" -w "$W/linux" localhost/op6t-kbuild:gcc15 "$@"
}
mk() { ctr make -j"${J:-7}" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- CC=aarch64-linux-gnu-gcc-15 HOSTCC=gcc-15 \
	LOCALVERSION= KBUILD_BUILD_USER=op6t KBUILD_BUILD_HOST=laptop "$@"; }

prep() {
	[ ! -e "$W/linux" ] || { echo "$W/linux уже есть, удалите вместе с $W/lgit" >&2; exit 1; }
	mkdir -p "$W/src" "$W/linux"; cd "$W/src"
	for r in "$W"/dl/*.src.rpm; do rpm2cpio "$r" | cpio -idmu --quiet; done
	tar -C "$W/linux" --strip-components=1 -xf kernel-source-7.0.tar
	GIT_DIR=$W/lgit git init -q
	g config user.name op6t; g config user.email op6t@localhost; g config core.bare false
	g add -A -f .; g commit -qm kernel-source-7.0
	g apply --whitespace=nowarn "$W/src/kernel-image-qualcomm-sdm845-7.1.0-alt1.rc1.patch"
	g add -A -f .; g commit -qm "ALT 7.1.0-alt1.rc1"; g tag alt
	grep -v '^#' "$H/series" | while read -r p; do
		g apply --index --whitespace=nowarn -C2 "$P/$p" || { echo "НЕ ЛЁГ $p" >&2; exit 1; }
		g commit -qm "$p"
	done
	g tag op6t2
	sed -i "s/^EXTRAVERSION =.*/EXTRAVERSION = ${V#7.1.0}/" "$W/linux/Makefile"
}
patch() {
	mkdir -p "$W/rpm"
	g diff --binary alt op6t2 > "$W/rpm/op6t2.patch"
	cp "$BT" "$W/rpm/op6t2-bt-dtb.patch"
	cp "$W/src/kernel-image-qualcomm-sdm845-7.1.0-alt1.rc1.patch" "$H/kernel-image-sdm845.spec" "$W/rpm/"
}
build() {
	mk defconfig sdm845.config misc.config pmos.config altlinux.config
	# без отладочной информации: имена функций в трассах даёт kallsyms
	ctr scripts/config -d DEBUG_INFO_DWARF_TOOLCHAIN_DEFAULT -e DEBUG_INFO_NONE
	mk olddefconfig
	mk Image modules dtbs
}
btdtb() {	# второй dtb: с линиями Bluetooth-гарнитуры; дерево возвращается как было
	cp "$W/linux/$DTB" "$W/fajita.dtb"
	g apply -C2 "$BT"; mk "${DTB#arch/arm64/boot/dts/}"; mv "$W/linux/$DTB" "$W/fajita-bt.dtb"
	g apply -R -C2 "$BT"; mk "${DTB#arch/arm64/boot/dts/}"; cmp "$W/linux/$DTB" "$W/fajita.dtb"
}
alt() {	# ath10k_snoc без опыта crashlog/0083, на случай если падения станут чаще
	local X=$P/crashlog/kernel/0083-wifi-ath10k-keep-the-MSA-region-over-a-modem-restart.patch K=drivers/net/wireless/ath/ath10k
	g apply -R -C1 "$X"; mk modules; cp "$W/linux/$K/ath10k_snoc.ko" "$W/ath10k_snoc.ko"
	g apply -C1 "$X"; mk modules
}
pack() {
	btdtb; alt
	O=$W/out/op6t2; rm -rf "$W/out"; mkdir -p "$O/boot/devicetree/$V/qcom" "$O/boot/devicetree/$V-bt/qcom" "$O/alt"
	mk -s modules_install INSTALL_MOD_PATH="$O" DEPMOD=true
	rm -f "$O/lib/modules/$V/build" "$O/lib/modules/$V/source"
	cp "$W/linux/arch/arm64/boot/Image" "$O/boot/vmlinuz-$V"
	cp "$W/linux/.config" "$O/boot/config-$V"; cp "$W/linux/System.map" "$O/boot/System.map-$V"
	cp "$W/fajita.dtb" "$O/boot/devicetree/$V/qcom/sdm845-oneplus-fajita.dtb"
	cp "$W/fajita-bt.dtb" "$O/boot/devicetree/$V-bt/qcom/sdm845-oneplus-fajita.dtb"
	ctr depmod -b "$O" -e -F System.map "$V" 2>&1 | tee "$W/depmod.log"
	cp "$W/ath10k_snoc.ko" "$O/alt/"
	cp "$H/install.sh" "$O/"
	(cd "$O" && find boot lib alt -type f | sort | xargs sha256sum > SHA256SUMS)
	tar -C "$W/out" --owner=0 --group=0 -I 'zstd -10 -T4' -cf "$W/kernel-op6t2.tar.zst" op6t2
	(cd "$W" && sha256sum kernel-op6t2.tar.zst | tee kernel-op6t2.tar.zst.sha256)
}
for s in ${*:-prep patch build pack}; do "$s"; done
