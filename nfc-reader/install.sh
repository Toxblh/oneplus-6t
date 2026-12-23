#!/bin/sh -e
# Install nfc-reader system-wide (run as root on the phone).
cd "$(dirname "$0")"
make -C flipper
install -Dm755 flipper/mosgortrans /usr/libexec/nfc-reader/flipper/mosgortrans
install -Dm644 flipper/skylanders.nfc /usr/libexec/nfc-reader/flipper/skylanders.nfc
install -Dm644 card_keys.py /usr/libexec/nfc-reader/card_keys.py
install -Dm644 flipper_cards.py /usr/libexec/nfc-reader/flipper_cards.py
install -Dm644 tagops.py /usr/libexec/nfc-reader/tagops.py
install -Dm644 classic.py /usr/libexec/nfc-reader/classic.py
install -Dm644 dumps.py /usr/libexec/nfc-reader/dumps.py
install -Dm755 nfcd.py /usr/libexec/nfc-reader/nfcd.py
install -Dm755 nfc_reader.py /usr/libexec/nfc-reader/nfc_reader.py
install -Dm644 data/nfc-reader.socket /etc/systemd/system/nfc-reader.socket
install -Dm644 data/nfc-reader@.service /etc/systemd/system/nfc-reader@.service
install -Dm644 data/org.oneplus6t.NfcReader.desktop /usr/share/applications/org.oneplus6t.NfcReader.desktop
systemctl daemon-reload
systemctl disable --now neard.service 2>/dev/null || true
systemctl enable --now nfc-reader.socket
