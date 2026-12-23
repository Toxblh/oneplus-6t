#!/bin/bash
# Experiment: tell q6voice the ADSP speaks CVD 2.3 (CREATE_FULL_CONTROL_SESSION_V3 + topology commit),
# so the DSP accepts SM_ECNS_V2 (0x10F89). Needs a reboot. Kernel package update overwrites the dtb (= auto revert).
#   install - back up dtb, install patched one (adds qcom,cvd-v2.3 to .../apr-service@9/dais)
#   revert  - restore original dtb
set -e
DTB=/boot/dtb/qcom/sdm845-oneplus-fajita.dtb
DIR=$(dirname "$(readlink -f "$0")")
case "$1" in
  install) sudo test -e "$DTB.orig" || sudo cp -a "$DTB" "$DTB.orig"
           sudo install -m644 "$DIR/sdm845-oneplus-fajita-cvd23.dtb" "$DTB"; echo "installed, reboot to apply" ;;
  revert)  sudo cp -a "$DTB.orig" "$DTB"; echo "reverted, reboot to apply" ;;
  *) echo "usage: $0 install|revert"; exit 1 ;;
esac
sudo sha256sum "$DTB"
