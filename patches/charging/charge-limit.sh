#!/bin/sh
# OnePlus 6T: input current limit (ICL) of pmi8998-charger by battery temperature.
# Mainline qcom_smbx sets the DCP ICL once on plug-in and has no temperature
# regions; the stock kernel cut charging to 875 mA above 45 C and stopped at 53 C.
# Runs as root, polls every 20 s, writes only when on a DCP or a USB PD contract and
# the value changes. A dock looks like a computer (SDP, 500 mA) to the charger although
# it has promised 3 A over PD: the phone went flat in it.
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

# $1 = wanted, $2 = usb_type of the charger, $3 = usb_type of the port, $4 = what it promised -> ICL in uA, empty: hands off
allowed() {
	case $3 in *'[PD'*) if [ "$4" -gt 500000 ]; then [ "$1" -lt "$4" ] && echo "$1" || echo "$4"; return; fi;; esac
	case $2 in *'[DCP]'*) echo "$1";; esac
}

if [ "$1" = --selftest ]; then
	for c in -10:500000 50:1000000 300:$BOOST_UA 449:$BOOST_UA 450:1000000 600:500000; do
		[ "$(pick_icl "${c%%:*}")" = "${c#*:}" ] || { echo "FAIL $c"; exit 1; }
	done
	[ "$(allowed 1800000 'Unknown [SDP] DCP' 'C [PD] PD_PPS' 3000000)" = 1800000 ] && [ "$(allowed 1800000 '[SDP]' 'C [PD]' 900000)" = 900000 ] &&
		[ "$(allowed 1800000 'SDP [DCP]' '[C] PD' 0)" = 1800000 ] && [ -z "$(allowed 1800000 '[SDP] DCP' '[C] PD' 500000)" ] || { echo "FAIL allowed"; exit 1; }
	echo ok; exit 0
fi

while sleep 20; do
	[ "$(cat $CHG/online)" = 1 ] || continue
	port=$(echo /sys/class/power_supply/tcpm-source-psy-*); pd=0; [ "$(cat "$port/online" 2>/dev/null)" = 1 ] && pd=$(cat "$port/current_max")
	want=$(allowed "$(pick_icl "$(cat $BAT/temp)")" "$(cat $CHG/usb_type)" "$(cat "$port/usb_type" 2>/dev/null)" "$pd")
	[ -n "$want" ] || continue
	# ICL reads back in 25 mA steps; compare loosely
	have=$(cat $CHG/current_max)
	[ $((have - want)) -gt -25000 ] && [ $((have - want)) -lt 25000 ] && continue
	echo "$want" > $CHG/current_max && logger -t charge-limit "ICL $have -> $want (temp $(cat $BAT/temp))"
done
