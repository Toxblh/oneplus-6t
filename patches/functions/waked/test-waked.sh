#!/bin/sh
# Does the RTC alarm follow the list of alarms? Seconds left are printed; nothing sleeps, the alarm is cleared at the end.
R=/sys/class/rtc/rtc0
c() { m=$1; shift; busctl call de.seath.Waked /de/seath/Waked/Alarm de.seath.Waked "$m" "$@" >/dev/null; }
left() { a=$(cat $R/wakealarm); [ -n "$a" ] && echo $((a - $(cat $R/since_epoch))) || echo none; }
ok() { l=$(left); echo "$1: $l"; case $2 in none) [ "$l" = none ];; *) [ "$l" != none ] && [ "$l" -ge $(($2 - 4)) ] && [ "$l" -le "$2" ];; esac || { echo FAIL; r=1; }; }
r=0; n=$(date +%s)
[ "$(left)" = none ] || { echo "an alarm is set already, not touching it"; exit 2; }
c Add st a $((n + 7200)); ok "one, in 7200" 7200
c Add st b $((n + 3600)); ok "an earlier one, in 3600" 3600
c Update st b $((n + 1800)); ok "moved to 1800" 1800
c Remove s b; ok "the earlier one removed, 7200 left" 7200
c Remove s a; ok "all removed" none
exit $r
