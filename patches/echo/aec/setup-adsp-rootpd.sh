#!/bin/sh
# Serve the ADSP its dynamic AVS modules (mmecns_module.so.1 = SM_ECNS_V2 / FluenceV5,
# fluence_voiceplus_module.so.1, ...) from the phone's own dsp_a partition through a
# root-PD hexagonrpcd. Without it every topology whose algorithm lives in those modules
# (0x10F89, 0x10F72-74, 0x10F86-88) fails TOPOLOGY_COMMIT. Nothing is redistributed:
# the files are copied from this phone's partitions into /var/lib/oneplus-dsp.
set -eu
R=/var/lib/oneplus-dsp
m=$(mktemp -d)
mount -o ro /dev/disk/by-partlabel/dsp_a $m
mkdir -p $R/dsp
rm -rf $R/dsp/adsp; cp -a $m/adsp $R/dsp/adsp
umount $m; rmdir $m
v=$(mktemp -d)
mount -o ro,noload /dev/disk/by-partlabel/vendor_a $v
rm -rf $R/acdb; cp -a $v/etc/acdbdata $R/acdb
umount $v; rmdir $v
chmod -R a+rX $R
mkdir -p /etc/systemd/system/hexagonrpcd-adsp-rootpd.service.d
cat > /etc/systemd/system/hexagonrpcd-adsp-rootpd.service.d/oneplus-aec.conf <<EOC
# OnePlus 6T: the stock unit skips itself when an SDSP exists (sensors live there),
# but the ADSP root PD is still needed to load the AVS voice modules.
[Unit]
ConditionPathExists=
ConditionPathExists=/dev/fastrpc-adsp
[Service]
ExecStart=
ExecStart=/usr/local/bin/hexagonrpcd -f /dev/fastrpc-adsp -d adsp -R $R
EOC
systemctl daemon-reload
systemctl enable hexagonrpcd-adsp-rootpd.service
ls $R/dsp/adsp | grep -E "ecns|fluence"
