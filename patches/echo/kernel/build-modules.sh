#!/bin/sh
# Build the q6 voice modules with ACDB calibration support for an installed kernel, on the phone.
# usage: build-modules.sh KERNEL_TREE [install]
#   KERNEL_TREE  configured and built tree of the target kernel (has Module.symvers), for example
#                ~/RPM/BUILD/kernel-image-*/kernel-source-7.0
#   install      also put them into /lib/modules/<release>/updates/q6echo; takes effect after a reboot.
#                Never rmmod/modprobe the q6 modules or restart the ADSP on a live phone: it deadlocks.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
T=$(cd "$1" && pwd)
V=$(cat "$T/include/config/kernel.release")
D=sound/soc/qcom/qdsp6
W=${WORK:-$HOME/q6op-$V}
[ -s "$T/Module.symvers" ] || { echo "no Module.symvers in $T" >&2; exit 1; }
[ ! -e "$W" ] || { echo "$W exists, remove it first" >&2; exit 1; }
mkdir -p "$W/sound/soc/qcom"
cp -r "$T/$D" "$W/sound/soc/qcom/"
cp "$T"/sound/soc/qcom/*.h "$W/sound/soc/qcom/"
cd "$W"
find . \( -name '*.o' -o -name '*.ko' -o -name '*.mod*' -o -name '.*.cmd' \) -delete
for p in "$HERE"/000*.patch; do patch -p1 < "$p"; done
nice make -C "$T" M="$W/$D" -j4 modules
cd "$D"
MODS="q6core.ko q6cvp.ko q6mvm.ko q6voice.ko q6voice-common.ko"
for m in $MODS; do /sbin/modinfo -F vermagic "$m" | grep -q "^$V " || { echo "$m: wrong vermagic" >&2; exit 1; }; done
echo "built for $V in $W/$D"
[ "${2:-}" = install ] || exit 0
sudo install -d "/lib/modules/$V/updates/q6echo"
sudo install -m644 $MODS "/lib/modules/$V/updates/q6echo/"
sudo depmod -a "$V"
sync
echo "installed, reboot into $V"
