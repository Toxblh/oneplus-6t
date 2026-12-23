#!/bin/sh
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
sed "s|/etc/default/oneplus-aec|$tmp/config|g;s|/lib/firmware|$tmp/fw|;s|/sys/module|$tmp/modules|;s|/dev/kmsg|$tmp/mark|" aec-activate.sh > "$tmp/run"
cd "$tmp"
fw=qcom/sdm845/oneplus6/voice
setdir=$fw/rx7-tx4
mkdir -p fw/$setdir modules/q6voice/parameters modules/q6core/parameters
cal=modules/q6voice/parameters/cal_dir
touch "$cal" modules/q6core/parameters/custom_topologies
echo data > fw/$fw/custom-topologies.bin
for f in devcfg static static-col vol vol-col; do echo data > fw/$setdir/$f.bin; done
printf 'tx_topology=0x10f89\nrx_topology=0x1000bff2\n' > fw/$setdir/topology.txt
activate() (
	logger() { :; }
	sleep() { :; }
	systemctl() { return 0; }
	amixer() { echo "$*" >> mixer; }
	dmesg() { cat mark; echo "DSP register topologies: status $status_code"; echo "DSP deregister topologies: status 0"; }
	. ./run
)
status_code=0
activate
test "$(cat "$cal")" = "$setdir"
grep -q 'TX Topology 69513$' mixer
status_code=1
if activate; then exit 1; fi
test "$(od -An -tu1 "$cal" | tr -d ' ')" = 0
tail -2 mixer | grep -q 'TX Topology 69489$'
tail -1 mixer | grep -q 'RX Topology 69495$'
status_code=0
rm fw/$setdir/vol-col.bin
if activate; then exit 1; fi
echo AEC=0 > config
activate
echo PASS
