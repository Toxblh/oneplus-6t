#!/bin/sh
# Build and run the HVX test on the phone. Touches only the cDSP, needs root for /dev/fastrpc-cdsp.
# usage: run.sh FASTRPC_H HEXAGONRPC_SOURCE_DIR
#   FASTRPC_H: include/uapi/misc/fastrpc.h of a kernel tree
#   HEXAGONRPC_SOURCE_DIR: linux-msm/hexagonrpc 3702396 with ../../echo/hexagonrpc/0001 and 0002 applied
# Signed modules are taken from the phone's own vendor partition, nothing is downloaded.
# OWN=1 also tries our own code (hvx-blur.c): the DSP refuses an unsigned file, and the cDSP crashed and restarted
# itself in all three such runs on 2026-12-23. Do not use OWN=1 without a signature.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
D=${DSP_DIR:-$HOME/compute}
FW=/var/lib/droid-juicer/sensors/dsp/cdsp
mkdir -p "$D/dsp/cdsp" "$D/include/misc"
cp "$1" "$D/include/misc/fastrpc.h"
ln -sf $FW/* "$D/dsp/cdsp/"
for m in hexagon_nn halide_hexagon_remote; do
	M=$D/dsp/cdsp/lib${m}_skel.so
	[ -s "$M" ] || sudo debugfs -R "cat /lib/rfsa/adsp/lib${m}_skel.so" /dev/disk/by-partlabel/vendor_a > "$M" 2>/dev/null
done
if [ -n "${OWN:-}" ]; then
	clang --target=hexagon -mcpu=hexagonv65 -mhvx=v65 -mhvx-length=128B -O2 -ffreestanding -fPIC -G0 -c "$HERE/hvx-blur.c" -o "$D/hvx-blur.o"
	ld.lld -shared -soname hvx-blur.so -z max-page-size=4096 --hash-style=sysv "$D/hvx-blur.o" -o "$D/hvx-blur.so"
fi
gcc -O3 -I"$D/include" -I"$2/include" "$HERE/cdsp-run.c" "$2"/libhexagonrpc/*.c "$2"/libhexagonrpc/interface/*.c -o "$D/cdsp-run"
# own copy: the packaged daemon keeps serving the sensors
gcc -O2 ${VERBOSE:+-DHEXAGONRPC_VERBOSE=1} -I"$D/include" -I"$2/include" "$2"/hexagonrpcd/*.c "$2"/hexagonrpcd/interface/*.c \
	"$2"/libhexagonrpc/*.c "$2"/libhexagonrpc/interface/*.c -o "$D/hexagonrpcd"
# The DSP's root process needs a file server as well, or opening any module in a new process never returns.
R="-f /dev/fastrpc-cdsp -d cdsp -R $D"
sudo timeout "${T:-20}" "$D/hexagonrpcd" $R > "$D/root.log" 2>&1 &
sleep 1
sudo env ${OWN:+HVX_SO="$D/hvx-blur.so"} stdbuf -oL timeout "${T:-20}" "$D/hexagonrpcd" $R -c $FW/fastrpc_shell_3 -p "$D/cdsp-run" || true
