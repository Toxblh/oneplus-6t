#!/bin/sh
# VoLTE (IMS) on OnePlus 6T / ALT Mobile: the IMS stack lives in the modem,
# Linux only has to (1) pick an MBN with IMS enabled, (2) serve the QMI
# "IMS Data" service (81voltd) so the modem can get its ims PDN through MM,
# (3) bring the ims bearer's netdev up with its address.
#
#   volte.sh status        read-only snapshot (safe any time)
#   volte.sh mbn-row       activate ROW_Commercial MBN   (MODEM RESETS!)
#   volte.sh mbn-orig      back to Oversea-Commercial_DS (MODEM RESETS!)
#   volte.sh start         start 81voltd, wait for ims bearer, bring iface up
#   volte.sh iface         (re)configure the ims bearer netdev only
#   volte.sh watch         keep the ims netdev configured, for volte.service
#   volte.sh stop          stop 81voltd (bearer stays: use mbn-orig or low-power cycle)
#
# The MBN choice only survives a reboot with efs-files.sh on, made for both
# subscriptions with qmi-pdc.py (see README). qmicli can't do that.
set -eu
Q="qmicli -d qrtr://0 -p"
ROW=ROW_Commercial
ORIG=Oversea-Commercial_DS

cfg_id() { # description -> PDC config id
    $Q --pdc-list-configs=software | awk -v d="$1" '
        /Description:/ {sub(/.*Description: */,""); cur=$0}
        /ID:/ && cur==d {print $2; exit}'
}

wait_modem() {
    for i in $(seq 1 90); do
        mmcli -m any -K 2>/dev/null | grep -q 'modem.generic.state *: \(registered\|connected\|enabled\)' && return 0
        sleep 2
    done
    echo "modem did not come back in 180 s; try: systemctl restart ModemManager" >&2
    return 1
}

activate() {
    id=$(cfg_id "$1"); [ -n "$id" ] || { echo "no PDC config '$1'" >&2; exit 1; }
    $Q --pdc-list-configs=software | grep -B3 'Status: *Active' | grep -q "Description: $1\$" \
        && { echo "$1 already active"; return 0; }
    echo "activating $1 ($id); modem will reset"
    $Q --pdc-activate-config="software,$id" || true   # modem drops off mid-reply
    sleep 5; wait_modem
    $Q --pdc-list-configs=software | grep -B3 'Status: *Active' | grep Description || true
}

ims_bearer() { # path of the connected bearer with apn ims
    for b in $(mmcli -m any -K | sed -n 's/^modem.generic.bearers.value.*: //p'); do
        mmcli -b "$b" -K | grep -q '^bearer.properties.apn *: ims$' && { echo "$b"; return 0; }
    done
    return 0
}

iface() {
    b=$(ims_bearer); [ -n "$b" ] || { echo "no ims bearer yet" >&2; return 1; }
    kv() { mmcli -b "$b" -K | sed -n "s/^bearer\.$1 *: //p"; }
    dev=$(kv status.interface)
    ip link set "$dev" up
    a4=$(kv ipv4-config.address); p4=$(kv ipv4-config.prefix)
    a6=$(kv ipv6-config.address); p6=$(kv ipv6-config.prefix)
    [ "$p6" = "--" ] && p6=64
    ip addr flush dev "$dev"
    [ "$a4" != "--" ] && ip addr add "$a4/$p4" dev "$dev"
    [ "$a6" != "--" ] && ip -6 addr add "$a6/$p6" dev "$dev" nodad
    echo "ims bearer $b on $dev: v4=$a4 v6=$a6"   # no default route on purpose
}

status() {
    $Q --pdc-list-configs=software | grep -B3 'Status: *Active' | grep Description
    $Q --nas-get-system-info | grep -E 'IMS voice support|Voice support|MCC|MNC' || true
    $Q --nas-get-system-selection-preference | grep -E 'Voice domain|Usage' || true
    $Q --imsa-get-ims-registration-status 2>&1 || true
    $Q --imsa-get-ims-services-status 2>&1 || true
    $Q --ims-get-ims-services-enabled-setting 2>&1 || true
    $Q --wds-get-profile-list=3gpp | grep -E '^\s*\[|APN:' || true
    systemctl is-active 81voltd || true
    b=$(ims_bearer)
    if [ -n "$b" ]; then mmcli -b "$b" | grep -E 'connected|interface|apn'; else echo "no ims bearer"; fi
}

case "${1:-status}" in
    status)   status ;;
    mbn-row)  activate "$ROW" ;;
    mbn-orig) systemctl stop 81voltd || true; activate "$ORIG" ;;
    start)
        systemctl start 81voltd
        for i in $(seq 1 30); do iface 2>/dev/null && exit 0; sleep 2; done
        echo "modem did not ask for ims PDN in 60 s (journalctl -u 81voltd); IMS off in this MBN?" >&2; exit 1 ;;
    iface)    iface ;;
    watch)    # the bearer is made anew after a loss of coverage, without its address
        while :; do
            b=$(ims_bearer 2>/dev/null) || b=
            if [ -n "$b" ]; then
                dev=$(mmcli -b "$b" -K | sed -n 's/^bearer.status.interface *: //p')
                a=$(mmcli -b "$b" -K | sed -n 's/^bearer.ipv[46]-config.address *: //p' | grep -v '^--' | head -1)
                [ -n "$a" ] && ! ip addr show dev "$dev" 2>/dev/null | grep -qF "$a" && { iface >/dev/null && echo "ims netdev $dev is up" || true; }
            fi
            sleep 20
        done ;;
    stop)     systemctl stop 81voltd ;;
    *)        sed -n 2,15p "$0"; exit 2 ;;
esac
