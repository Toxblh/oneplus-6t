#!/bin/sh
# Load op6t_clkfix and drain what has leaked already: the count that stays when UFS is gated.
D=/sys/kernel/debug/clk; P=/sys/module/op6t_clkfix/parameters
[ -d $P ] || insmod "$(dirname "$0")/op6t_clkfix.ko" || exit 1
sleep 0.5
m=999999; for i in $(seq 80); do c=$(cat $D/gcc_ufs_phy_axi_clk/clk_enable_count); [ $c -lt $m ] && m=$c; sleep 0.05; done
echo $m > $P/ufs; echo "ufs: $m"
if [ "$(cat /sys/devices/platform/soc@0/ac4a000.cci/power/runtime_status)" = suspended ]; then
	c=$(cat $D/cam_cc_cci_clk/clk_enable_count); echo $c > $P/cci; echo "cci: $c"
fi
