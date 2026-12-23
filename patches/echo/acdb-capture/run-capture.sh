#!/bin/sh
# Run the OnePlus vendor ACDB loader (bionic) in a throwaway chroot on the phone and dump
# the voice calibration it would send to the DSP. Nothing is copied off the phone's own
# partitions; output goes to $OUT (default /var/lib/oneplus-acdb).
# usage: sudo ./run-capture.sh [OUT]   (env ACDB_PAIRS="rx:tx ..." to choose devices)
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${1:-/var/lib/oneplus-acdb/capture}
W=/run/acdbcap
PAIRS=${ACDB_PAIRS:-"7:4 7:41 15:11 14:11 7:4:1 7:41:1"}
mkdir -p $W/m/s $W/m/v $W/m/rt $W/root "$OUT"
mountpoint -q $W/m/s || mount -o ro,noload /dev/disk/by-partlabel/system_a $W/m/s
mountpoint -q $W/m/v || mount -o ro,noload /dev/disk/by-partlabel/vendor_a $W/m/v
if ! mountpoint -q $W/m/rt; then
	[ -f $W/rt.img ] || unzip -p $W/m/s/system/apex/com.android.runtime.release.apex apex_payload.img > $W/rt.img
	mount -o ro,loop,noload $W/rt.img $W/m/rt
fi
R=$W/root
mountpoint -q $R || mount -t tmpfs tmpfs $R
mkdir -p $R/system $R/vendor $R/apex/com.android.runtime $R/dev $R/proc $R/out $R/sys/devices/soc0 $R/shim $R/data/vendor/audio
mountpoint -q $R/system || mount --bind $W/m/s/system $R/system
mountpoint -q $R/vendor || mount --bind $W/m/v $R/vendor
mountpoint -q $R/apex/com.android.runtime || mount --bind $W/m/rt $R/apex/com.android.runtime
# no linker namespaces: hide ld.config so the linker falls back to plain search paths
touch $R/empty
mountpoint -q $R/system/etc/ld.config.29.txt || mount --bind $R/empty $R/system/etc/ld.config.29.txt
for d in null zero urandom random; do touch $R/dev/$d; mountpoint -q $R/dev/$d || mount --bind /dev/$d $R/dev/$d; done
mountpoint -q $R/proc || mount -t proc proc $R/proc
echo MTP > $R/sys/devices/soc0/hw_platform
echo 8 > $R/sys/devices/soc0/platform_subtype_id 2>/dev/null || true
cp "$HERE/shim.so" $R/shim/shim.so
mountpoint -q $R/out || mount --bind "$OUT" $R/out
rc=0
env -i ACDB_CAPTURE=1 ACDB_OUT=/out ACDB_PAIRS="$PAIRS" \
	LD_LIBRARY_PATH=/vendor/lib64:/system/lib64/vndk-sp-29:/system/lib64/vndk-29:/system/lib64:/apex/com.android.runtime/lib64 \
	LD_PRELOAD=/shim/shim.so /usr/sbin/chroot $R /system/bin/toybox true || rc=$?
echo "exit $rc"; tail -n 30 "$OUT/log.txt" 2>/dev/null
umount -R $R 2>/dev/null || umount -lR $R
exit $rc
