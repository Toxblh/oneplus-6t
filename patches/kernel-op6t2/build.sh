#!/bin/sh
# Собрать ядро op6t2 на ноутбуке x86_64. Стадии: prep build pack (по умолчанию все).
# Нужны 25 ГБ в ~/.cache/op6t-kernel, образ localhost/op6t-kbuild:gcc15 (Containerfile рядом) и там же, в W:
#   ks/kernel-source-7.0.tar  из kernel-source-7.0-0-alt1.src.rpm
#   srpm/*.patch              из kernel-image-qualcomm-sdm845-7.1.0-alt1.rc1.src.rpm (Sisyphus)
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
W=$HOME/.cache/op6t-kernel
V=7.1.0-qualcomm-sdm845-alt1.rc1.op6t2
mkdir -p "$W/tmp"; export TMPDIR="$W/tmp"
ctr() {
	nice -n19 podman run --rm -i --memory=3g --memory-swap=4g --cpus=4 --security-opt label=disable \
		-v "$W:$W" -v "$HERE/..:/patches:ro" -w "$W/linux" -e W="$W" -e V="$V" localhost/op6t-kbuild:gcc15 "$@"
}
mk() { ctr make -j4 ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- CC=aarch64-linux-gnu-gcc-15 HOSTCC=gcc-15 \
	KBUILD_BUILD_USER=op6t KBUILD_BUILD_HOST=laptop "$@"; }

prep() {
	[ ! -e "$W/linux" ] || { echo "$W/linux уже есть, удалите" >&2; exit 1; }
	tar -C "$W" -xf "$W/ks/kernel-source-7.0.tar"; mv "$W/kernel-source-7.0" "$W/linux"
	ctr patch -p1 -s -i ../srpm/kernel-image-qualcomm-sdm845-7.1.0-alt1.rc1.patch
	ctr sh /patches/kernel-op6t2/apply.sh
	sed -i "s/^EXTRAVERSION =.*/EXTRAVERSION = ${V#7.1.0}/" "$W/linux/Makefile"
	mk defconfig sdm845.config misc.config pmos.config altlinux.config
	# без отладочной информации: имена функций в трассах даёт kallsyms
	ctr scripts/config -d DEBUG_INFO_DWARF_TOOLCHAIN_DEFAULT -e DEBUG_INFO_NONE
	mk olddefconfig
}
build() {
	mk Image modules dtbs
	rm -rf "$W/aod"; cp -r "$HERE/../aod/kernel" "$W/aod"	# внешний модуль, на op6t1 лежит в updates/aod
	mk M="$W/aod" modules
}
pack() {
	O=$W/out/op6t2; rm -rf "$W/out"; mkdir -p "$O/boot/devicetree/$V/qcom" "$O/boot/devicetree/$V-nobt/qcom"
	mk modules_install INSTALL_MOD_PATH="$O" DEPMOD=true
	mk M="$W/aod" modules_install INSTALL_MOD_PATH="$O" DEPMOD=true
	rm -f "$O/lib/modules/$V/build" "$O/lib/modules/$V/source"
	cp "$W/linux/arch/arm64/boot/Image" "$O/boot/vmlinuz-$V"
	cp "$W/linux/.config" "$O/boot/config-$V"; cp "$W/linux/System.map" "$O/boot/System.map-$V"
	cp "$W/linux/arch/arm64/boot/dts/qcom/sdm845-oneplus-fajita.dtb" "$O/boot/devicetree/$V/qcom/"
	cp "$O/boot/devicetree/$V/qcom/"*.dtb "$O/boot/devicetree/$V-nobt/qcom/"
	# запасной dtb без второго SLIMbus (bt-headset/0005): главный подозреваемый, если телефон упадёт
	ctr sh -eu -c 'D=../out/op6t2/boot/devicetree/$V-nobt/qcom/sdm845-oneplus-fajita.dtb
		fdtput -r $D /sound/btsco-dai-link /sound/btscocap-dai-link /bluetooth-audio
		fdtput -t s $D /soc@0/slim-ngd@17240000 status disabled
		fdtput -t s $D /soc@0/dma-controller@17204000 status disabled
		depmod -b ../out/op6t2 -e -F System.map $V 2>&1 | tee ../depmod.log'
	# ath10k_snoc без опытного 0083: заменить один файл, а не пересобирать
	P=/patches/crashlog/kernel/0083-wifi-ath10k-keep-the-MSA-region-over-a-modem-restart.patch
	K=drivers/net/wireless/ath/ath10k
	mkdir -p "$O/alt"
	ctr patch -R -p1 -s -i $P; mk $K/ath10k_snoc.ko; cp "$W/linux/$K/ath10k_snoc.ko" "$O/alt/"
	ctr patch -p1 -s -i $P; mk $K/ath10k_snoc.ko
	cp "$HERE/install.sh" "$O/"
	(cd "$O" && find alt boot lib -type f | sort | xargs sha256sum > SHA256SUMS)
	tar -C "$W/out" --owner=0 --group=0 -I 'zstd -10 -T4' -cf "$W/kernel-op6t2.tar.zst" op6t2
	sha256sum "$W/kernel-op6t2.tar.zst"
}
for s in ${*:-prep build pack}; do $s; done
