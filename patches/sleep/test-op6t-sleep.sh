#!/bin/sh
# Runs op6t-sleep against a fake /sys whose clock jumps forward on every "sleep". Nothing is suspended.
set -eu
cd "$(dirname "$0")"; t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
sed "s|/sys/|$t/sys/|g;s|/proc/|$t/proc/|g;s|/run/|$t/run/|g;s|/etc/default|$t/etc|g;s|echo freeze > $t/sys/power/state|freeze|;s|/dev/null|$t/null|g" op6t-sleep > "$t/s"
mkdir -p "$t/sys/class/rtc/rtc0" "$t/sys/power" "$t/proc" "$t/run" "$t/sys/class/backlight/x" "$t/sys/devices/platform/soc@0/100000.clock-controller"
R=$t/sys/class/rtc/rtc0
cat > "$t/stubs" <<E2
systemctl() { :; }; mmcli() { :; }; date() { echo 09; }; sleep() { echo \$((\$(cat $R/since_epoch) + \${1%.*} + 0)) > $R/since_epoch; }
# sleep until the alarm; it reads as empty once it has fired
freeze() { cat $R/wakealarm >> $t/slept; cat $R/wakealarm > $R/since_epoch; : > $R/wakealarm; echo "1: \$(wc -l < $t/slept) 0 0 0 0 0 0 0 pm8xxx_rtc_alarm" > $t/proc/interrupts; }
E2
run() { # alarm, seconds
	echo 1000 > $R/since_epoch; echo "$1" > $R/wakealarm; : > "$t/slept"; echo "$2" > "$t/run/op6t-sleep.max"
	echo "1: 0 0 0 0 0 0 0 0 pm8xxx_rtc_alarm" > "$t/proc/interrupts"; echo 5 > "$t/sys/power/wakeup_count"
	echo ${BL:-4} > "$t/sys/class/backlight/x/bl_power"
	timeout 20 sh -c ". $t/stubs; . $t/s" > "$t/out" || { cat "$t/out"; return 1; }
}
run "" 2000; [ "$(sed -n 1p "$t/slept")" = 1840 ]; grep -q "heartbeat" "$t/out"; [ "$(cat $R/wakealarm)" = 0 ]
run 1100 2000; [ "$(sed -n 1p "$t/slept")" = 1100 ]; grep -q "by alarm" "$t/out"      # rings on time
run 9000 500; [ "$(sed -n 1p "$t/slept")" = 1500 ]; [ "$(cat $R/wakealarm)" = 9000 ]  # put back afterwards
# under the always-on clock: every minute, and the heartbeat all the same
mkdir "$t/sys/class/backlight/x/device"; echo 1 > "$t/sys/class/backlight/x/device/hold"
BL=0
run "" 1000; [ "$(sed -n 1p "$t/slept")" = 1052 ]; [ "$(grep -c . "$t/slept")" -gt 14 ]; [ "$(grep -c heartbeat "$t/out")" = 2 ] # the second is the end of the test
echo ok
