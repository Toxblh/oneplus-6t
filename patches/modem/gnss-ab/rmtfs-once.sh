#!/bin/sh
# Loaded via a one-boot rmtfs.service drop-in. Only the firmware directory
# is overmounted. No Android partitions, bootloader slot or live SSR changes.
set -eu
umask 077
root=/var/lib/op6t-gnss-ab
base=/lib/firmware/droid-juicer/qcom/sdm845/OnePlus/enchilada
drop=/etc/systemd/system/rmtfs.service.d/zz-gnss-b.conf
work=/run/op6t-gnss-ab
original=/var/lib/rmtfs-volte
dry=no
if [ "${1:-}" = --dry-run ]; then
    dry=yes
    work=$(mktemp -d /run/op6t-gnss-check.XXXXXX)
    trap 'if mountpoint -q "$base"; then umount "$base"; fi; rm -rf -- "$work"' EXIT
elif mountpoint -q "$base" && [ -e "$work/ready" ]; then
    exec /usr/bin/rmtfs -o "$work/efs" -s
elif [ ! -f "$drop" ] || [ "$(cat "$root/armed-from")" = "$(cat /proc/sys/kernel/random/boot_id)" ]; then
    exec /usr/bin/rmtfs -o "$original" -s
else
    # Remove configuration before any change to firmware visibility.
    mv "$drop" "$root/consumed.conf"
    sync -f /etc/systemd/system/rmtfs.service.d
    mkdir -m700 "$work"
fi
test "$(cat /sys/module/firmware_class/parameters/path)" = /lib/firmware/droid-juicer
if [ "$dry" = no ]; then
    test "$(cat /sys/bus/platform/devices/4080000.remoteproc/remoteproc/remoteproc*/state)" = offline
fi
(cd "$root/b" && sha256sum -c SHA256SUMS)
cp -a "$original" "$work/efs"
mkdir "$work/fw"
for file in "$base"/*; do
    case "${file##*/}" in
        modem.mbn|mba.mbn) cp "$root/b/${file##*/}" "$work/fw/" ;;
        *) cp -a "$file" "$work/fw/" ;;
    esac
done
touch "$work/ready"
mount --bind "$work/fw" "$base"
if [ "$dry" = yes ]; then
    (cd "$base" && sha256sum -c "$root/b/SHA256SUMS")
    diff -qr "$original" "$work/efs"
    echo "B + private EFS staged in isolated mount namespace"
    exit 0
fi
echo "GNSS trial B: firmware bind active, private EFS in tmpfs"
exec /usr/bin/rmtfs -o "$work/efs" -s
