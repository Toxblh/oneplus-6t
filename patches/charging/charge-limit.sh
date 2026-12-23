#!/bin/sh
# OnePlus 6T: input current limit (ICL) of pmi8998-charger by battery temperature.
# Mainline qcom_smbx sets the DCP ICL once on plug-in and has no temperature
# regions; the stock kernel cut charging to 875 mA above 45 C and stopped at 53 C.
# Runs as root, polls every 20 s, writes only when on a DCP and the value changes.
# ponytail: ICL is a proxy for battery current (FCC is fixed at 1.95 A by the
# driver); a kernel thermal hook on FAST_CHARGE_CURRENT_CFG is the real fix.

CHG=/sys/class/power_supply/pmi8998-charger
BAT=/sys/class/power_supply/bq27411-0
BOOST_UA=${BOOST_UA:-2400000}   # calibration knob: 1800000 = stock

# $1 = battery temp in 0.1 C -> ICL in uA
pick_icl() {
	t=$1
	if   [ "$t" -lt 0 ];   then echo 500000
	elif [ "$t" -lt 120 ]; then echo 1000000
	elif [ "$t" -lt 450 ]; then echo "$BOOST_UA"
	elif [ "$t" -lt 530 ]; then echo 1000000
	else                        echo 500000
	fi
}

if [ "$1" = --selftest ]; then
	for c in -10:500000 50:1000000 300:$BOOST_UA 449:$BOOST_UA 450:1000000 600:500000; do
		[ "$(pick_icl "${c%%:*}")" = "${c#*:}" ] || { echo "FAIL $c"; exit 1; }
	done
	echo ok; exit 0
fi

while sleep 20; do
	[ "$(cat $CHG/online)" = 1 ] || continue
	grep -q '\[DCP\]' $CHG/usb_type || continue
	want=$(pick_icl "$(cat $BAT/temp)")
	# ICL reads back in 25 mA steps; compare loosely
	have=$(cat $CHG/current_max)
	[ $((have - want)) -gt -25000 ] && [ $((have - want)) -lt 25000 ] && continue
	echo "$want" > $CHG/current_max && logger -t charge-limit "ICL $have -> $want (temp $(cat $BAT/temp))"
done
