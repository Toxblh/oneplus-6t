#!/bin/sh
# aec-activate.sh — at boot: register the OnePlus custom voice topologies, point q6voice
# at the ACDB calibration and select the vendor vocproc topologies. On any failure the
# calls stay on the standard 0x10F71/0x10F77 without calibration (they keep working);
# the kernel also falls back to those by itself if a TOPOLOGY_COMMIT is refused.
# Settings: /etc/default/oneplus-aec  (AEC=0 to disable, SET=rx7-tx4|rx15-tx11|...)
set -u
AEC=1; SET=rx7-tx4; TX=; RX=
[ -f /etc/default/oneplus-aec ] && . /etc/default/oneplus-aec
FWREL=qcom/sdm845/oneplus6/voice
FW=/lib/firmware/$FWREL
M=/sys/module
log() { logger -t oneplus-aec "$*"; echo "$*"; }
mix() { amixer -q -c0 cset name="$1" "$2"; }
passthrough() {
	# param_string copies the input literally. A zero-byte write skips the setter.
	rc=0
	if [ -e "$M/q6voice/parameters/cal_dir" ]; then
		printf '\000' > "$M/q6voice/parameters/cal_dir" || rc=1
		[ -z "$(tr -d '\000' < "$M/q6voice/parameters/cal_dir")" ] || rc=1
	fi
	mix 'VoiceMMode1 TX Topology' 69489 || rc=1
	mix 'VoiceMMode1 RX Topology' 69495 || rc=1
	return "$rc"
}
fail() { log "FAIL: $* -> standard topologies, no calibration"; passthrough || log "Rollback incomplete"; exit 1; }

[ "$AEC" = 1 ] || { log "AEC=0: standard topologies"; passthrough; exit $?; }
n=0
until [ -e $M/q6voice/parameters/cal_dir ] && [ -e $M/q6core/parameters/custom_topologies ] \
      && amixer -c0 cget name='VoiceMMode1 TX Topology' >/dev/null 2>&1; do
	n=$((n + 1)); [ $n -gt 120 ] && fail "patched q6voice/q6core not loaded"
	sleep 1
done
for file in custom-topologies.bin "$SET/topology.txt" "$SET"/devcfg.bin "$SET"/static.bin "$SET"/static-col.bin "$SET"/vol.bin "$SET"/vol-col.bin; do
	[ -s "$FW/$file" ] || fail "missing or empty $FW/$file"
done
systemctl is-active --quiet hexagonrpcd-adsp-rootpd.service || fail "ADSP root PD inactive"
[ -n "$TX" ] || TX=$(sed -n 's/^tx_topology=//p' $FW/$SET/topology.txt)
[ -n "$RX" ] || RX=$(sed -n 's/^rx_topology=//p' $FW/$SET/topology.txt)

TX=$(printf '%d' "$TX") && [ "$TX" -gt 0 ] || fail "invalid TX topology"
RX=$(printf '%d' "$RX") && [ "$RX" -gt 0 ] || fail "invalid RX topology"
mark="oneplus-aec $$ $(date +%s)"
echo "$mark" > /dev/kmsg || fail "cannot mark kernel log"
echo $FWREL/custom-topologies.bin > $M/q6core/parameters/custom_topologies || fail "custom topologies not sent"
sleep 1
st=$(dmesg | sed -n "/$mark/,\$p" | sed -n 's/.* register topologies: status //p' | tail -1)
[ "$st" = 0 ] || [ "$st" = 0x0 ] || fail "DSP answered '$st' to the custom topologies"

printf '%s' "$FWREL/$SET" > $M/q6voice/parameters/cal_dir || fail "cannot set cal_dir"
[ "$(cat "$M/q6voice/parameters/cal_dir")" = "$FWREL/$SET" ] || fail "cal_dir mismatch"
mix 'VoiceMMode1 TX Topology' "$TX" && mix 'VoiceMMode1 RX Topology' "$RX" \
	|| fail "mixer refused topologies $TX/$RX"
log "AEC configured (verify during call): set $SET, TX $TX, RX $RX"
