#!/bin/sh
# Безопасная часть: ./install.sh; сторож (README, шаг 6): ./install.sh watchdog; откат: ./install.sh remove
set -eu
cd "$(dirname "$0")"
U="crash-report.service modem-crash-watch.service journal-pmsg.service screen-watchdog.service"
case "${1:-}" in
"")
    install -Dm755 crash-report /usr/local/sbin/crash-report
    install -m755 screen-watchdog /usr/local/sbin/screen-watchdog
    install -m644 etc/*.service /etc/systemd/system/
    install -Dm644 etc/85-devcoredump.rules /etc/udev/rules.d/85-devcoredump.rules
    install -Dm644 etc/journald.conf /etc/systemd/journald.conf.d/op6t-crash.conf
    install -Dm644 etc/sysctl.conf /etc/sysctl.d/90-op6t-crash.conf
    install -Dm644 etc/tmpfiles.conf /etc/tmpfiles.d/op6t-crash.conf
    install -Dm644 etc/tmpfiles-journal.conf /etc/tmpfiles.d/op6t-journal.conf
    systemd-tmpfiles --create /etc/tmpfiles.d/op6t-journal.conf
    systemd-tmpfiles --create /etc/tmpfiles.d/op6t-crash.conf
    systemctl daemon-reload
    udevadm control --reload
    systemctl restart systemd-journald
    /usr/lib/systemd/systemd-sysctl /etc/sysctl.d/90-op6t-crash.conf # понимает «-», sysctl -p в ALT нет
    systemctl enable systemd-pstore.service $U
    systemctl restart modem-crash-watch.service journal-pmsg.service screen-watchdog.service ;;
watchdog)
    grep -q panic /sys/class/watchdog/watchdog0/pretimeout_available_governors ||
        { echo "ядро без 0082, сторож не включаю" >&2; exit 1; }
    install -Dm644 etc/watchdog-tmpfiles.conf /etc/tmpfiles.d/op6t-watchdog.conf
    systemd-tmpfiles --create /etc/tmpfiles.d/op6t-watchdog.conf
    install -Dm644 etc/watchdog.conf /etc/systemd/system.conf.d/op6t-watchdog.conf
    systemctl daemon-reexec ;;
remove)
    systemctl disable --now $U || :
    rm -f /etc/systemd/system/crash-report.service \
        /etc/systemd/system/modem-crash-watch.service \
        /etc/systemd/system/journal-pmsg.service \
        /etc/systemd/system/devcoredump@.service \
        /etc/systemd/system/screen-watchdog.service /usr/local/sbin/screen-watchdog \
        /usr/local/sbin/crash-report \
        /etc/udev/rules.d/85-devcoredump.rules \
        /etc/systemd/journald.conf.d/op6t-crash.conf \
        /etc/sysctl.d/90-op6t-crash.conf \
        /etc/tmpfiles.d/op6t-crash.conf /etc/tmpfiles.d/op6t-journal.conf \
        /etc/tmpfiles.d/op6t-watchdog.conf \
        /etc/systemd/system.conf.d/op6t-watchdog.conf
    systemctl daemon-reload
    echo "Отчёты остались в /var/log/op6t-crash. Настройки ядра и сторож вернутся после перезагрузки." ;;
*) sed -n 2p "$0"; exit 2 ;;
esac
