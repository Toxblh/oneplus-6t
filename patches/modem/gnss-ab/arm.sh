#!/bin/sh
# Run on phone as root only after approval to reboot now.
set -eu
cd /var/lib/op6t-gnss-ab
drop=/etc/systemd/system/rmtfs.service.d/zz-gnss-b.conf
test ! -e "$drop"
test ! -e /run/op6t-gnss-ab
test "$(cat /sys/bus/platform/devices/4080000.remoteproc/remoteproc/remoteproc*/state)" = running
grep -qE '^(Charging|Full)$' /sys/class/power_supply/*/status
test "$(LC_ALL=C mmcli -m any --voice-list-calls 2>&1)" = 'No calls were found'
test "$(systemctl is-active rmtfs)" = active
unshare -m --propagation private /bin/sh rmtfs-once.sh --dry-run
cat /proc/sys/kernel/random/boot_id > armed-from
test "$(LC_ALL=C mmcli -m any --voice-list-calls 2>&1)" = 'No calls were found'
install -m644 zz-gnss-b.conf "$drop"
trap 'mv "$drop" not-booted.conf' EXIT
sync
systemctl reboot
trap - EXIT
