#!/bin/sh
# Let the modem work on copies of its EFS partitions, in files, so that what it
# writes (the MBN choice) survives a reboot while the partitions stay untouched.
#   efs-files.sh on    copy the partitions, switch rmtfs to the copies at the next boot
#   efs-files.sh off   back to the partitions, read-only, at the next boot
# Never restart rmtfs or the modem live: the phone crashes. Reboot instead.
set -eu
D=/var/lib/rmtfs-volte
C=/etc/systemd/system/rmtfs.service.d/volte.conf
case "${1:-}" in
on)
    [ -e "$D" ] && { echo "$D exists: remove it first for a fresh copy" >&2; exit 1; }
    mkdir -m 700 "$D"
    for m in modem_fs1:modemst1 modem_fs2:modemst2 modem_fsc:fsc modem_fsg:fsg \
             oem_stanvbk:oem_stanvbk oem_dycnvbk:oem_dycnvbk; do
        p=/dev/disk/by-partlabel/${m#*:}
        [ -e "$p" ] || { echo "no partition ${m#*:}, skipped"; continue; }
        dd if="$p" of="$D/${m%%:*}" bs=1M status=none
        cmp "$p" "$D/${m%%:*}"
    done
    chmod 600 "$D"/*; sync
    mkdir -p "${C%/*}"
    printf '[Service]\nExecStart=\nExecStart=/usr/bin/rmtfs -o %s -s\n' "$D" > "$C"
    systemctl daemon-reload; echo "on, reboot to apply" ;;
off)
    rm -f "$C"; systemctl daemon-reload; echo "off, reboot to apply; $D is kept" ;;
*)  sed -n 2,7p "$0"; exit 2 ;;
esac
