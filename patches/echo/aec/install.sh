#!/bin/sh
# On the phone, as root, from a copy of patches/echo: modules must already be in
# /lib/modules/$(uname -r)/updates/q6echo (see README), calibration made by acdb-capture.
set -eu
cd "$(dirname "$0")"
sh ./setup-adsp-rootpd.sh
install -m755 aec-activate.sh /usr/local/sbin/oneplus-aec-activate.sh
install -m644 oneplus-aec.service /etc/systemd/system/oneplus-aec.service
systemctl daemon-reload
systemctl enable oneplus-aec.service
# Not restarted here: an ADSP that already loaded its modules must not lose the root PD
# half way. Takes effect after a reboot.
echo "installed, reboot to apply"
