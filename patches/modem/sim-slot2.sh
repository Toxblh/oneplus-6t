#!/bin/sh
# The modem wakes up on SIM slot 1 after a reboot; the SIM is in slot 2. If ModemManager reports the
# modem failed with sim-missing, switch to slot 2 and let ModemManager pick the modem up again.
# ModemManager may retry the empty slot for over a minute before it says so: wait for its verdict.
SLOT=${SIM_SLOT:-2}
for i in $(seq 1 90); do
	info=$(mmcli -m any -K 2>/dev/null)
	case "$info" in
	*sim-missing*)
		echo "sim-missing: switching to slot $SLOT"
		mmcli -m any --set-primary-sim-slot="$SLOT"
		sleep 5
		systemctl restart ModemManager
		exit ;;
	*state-failed-reason*"--"*)
		# up and not failed: nothing to do once it is past initialisation
		echo "$info" | grep -qE "generic\.state +: (disabled|enabled|searching|registered|connected)" && exit 0 ;;
	esac
	sleep 2
done
echo "no verdict from ModemManager" >&2
exit 1
