#!/bin/sh
# Собрать модули и dtb для звонков через Bluetooth-гарнитуру, на телефоне. Ничего не ставит.
# build.sh ДЕРЕВО_ЯДРА КАТАЛОГ_patches/echo/kernel [ЕЩЁ_ПАТЧ...]
# Ещё патчи: чужие правки тех же файлов (sleep/0072 меняет sdm845.c, usb-headset/0001 меняет dtb)
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
T=$(cd "$1" && pwd)
ECHO=$(cd "$2" && pwd)
shift 2
EXTRA=$(for p; do readlink -f "$p"; done)
V=$(cat "$T/include/config/kernel.release")
W=${WORK:-$HOME/bt-headset-$V}
[ ! -e "$W" ] || { echo "$W уже есть, удалите" >&2; exit 1; }
mkdir -p "$W/src"
cd "$T"
cp -r --parents drivers/slimbus drivers/bluetooth sound/soc/qcom include/dt-bindings \
	sound/soc/codecs/Kconfig sound/soc/codecs/Makefile sound/soc/codecs/rt5663.h \
	scripts/dtc/include-prefixes arch/arm64/boot/dts/qcom/*845* arch/arm64/boot/dts/qcom/pm*.dtsi "$W/src"
cd "$W/src"
find . \( -name '*.o' -o -name '*.ko' -o -name '*.mod*' -o -name '.*.cmd' -o -name '*.dtb' \) -delete
for p in "$ECHO"/000*.patch "$HERE"/000*.patch $EXTRA; do patch -p1 < "$p"; done
echo 'obj-m := snd-soc-wcn3990-slim.o
snd-soc-wcn3990-slim-y := wcn3990-slim.o' > sound/soc/codecs/Makefile

# заголовки дерева идут в поиске раньше, поэтому новые номера портов подставляем через -include
cp include/dt-bindings/sound/qcom,q6dsp-lpass-ports.h "$W/ports.h"
b() { make -C "$T" M="$W/src/$1" CC="${CC:-gcc-15}" -j"${J:-3}" \
	KCFLAGS="-include $W/ports.h" modules; }
b drivers/slimbus
b drivers/bluetooth
b sound/soc/qcom
b sound/soc/codecs

D=arch/arm64/boot/dts/qcom
gcc -E -nostdinc -undef -D__DTS__ -x assembler-with-cpp -I"$W/src/include" -I"$D" \
	-I"$T/scripts/dtc/include-prefixes" "$D/sdm845-oneplus-fajita.dts" |
	"$T/scripts/dtc/dtc" -I dts -O dtb -i "$D" -o "$W/sdm845-oneplus-fajita.dtb" - 2> "$W/dtc.log"

mkdir "$W/modules"
cp drivers/slimbus/slim-qcom-ngd-ctrl.ko drivers/bluetooth/hci_uart.ko \
	sound/soc/codecs/snd-soc-wcn3990-slim.ko sound/soc/qcom/snd-soc-qcom-common.ko \
	sound/soc/qcom/snd-soc-sdm845.ko sound/soc/qcom/qdsp6/*.ko "$W/modules/"
for m in "$W"/modules/*.ko; do
	/sbin/modinfo -F vermagic "$m" | grep -q "^$V " || { echo "$m: чужой vermagic" >&2; exit 1; }
done
echo "готово: $W"
