#!/bin/bash
# Echo experiments for OnePlus 6T calls (q6voice). All changes are runtime-only and reversible.
#   status         - show current call-audio levels/topology
#   android        - mic gain like LineageOS mixer_paths_tavil.xml (ADC4 12, DEC7 84): ~5 dB less echo
#   quietmic       - ADC4 12, DEC7 75: ~14 dB less echo (and voice), for A/B test
#   restore        - back to current defaults (Mic source 0 dB => ADC4 20, DEC7 75, TX topology 69489)
#   topo-none      - TX topology NONE (0x10F70); takes effect from the NEXT call
#   topo-ecns      - TX topology SM_ECNS (0x10F71, kernel default); next call
#   topo-ecns2     - TX topology SM_ECNS_V2 (0x10F89, used by OnePlus ACDB for handset mic);
#                    works only with the cvd-v2.3 dtb (see cvd23.sh), else call audio fails to start
export XDG_RUNTIME_DIR=/run/user/$(id -u)
M=alsa_input.platform-sound.Voice_Call__Mic__source
src_db() { pactl -- set-source-volume "$M" "$1" 2>/dev/null || echo "(Voice Call profile not active: mic volume will be applied by ADC4 directly)"; }
case "$1" in
  status) ;;
  android)  src_db -2dB; amixer -q -c0 cset name='ADC4 Volume' 12; amixer -q -c0 cset name='DEC7 Volume' 84 ;;
  quietmic) src_db -2dB; amixer -q -c0 cset name='ADC4 Volume' 12; amixer -q -c0 cset name='DEC7 Volume' 75 ;;
  restore)  src_db 0dB; amixer -q -c0 cset name='ADC4 Volume' 20; amixer -q -c0 cset name='DEC7 Volume' 75
            amixer -q -c0 cset name='VoiceMMode1 TX Topology' 69489 ;;
  topo-none)  amixer -q -c0 cset name='VoiceMMode1 TX Topology' 69488 ;;
  topo-ecns)  amixer -q -c0 cset name='VoiceMMode1 TX Topology' 69489 ;;
  topo-ecns2) amixer -q -c0 cset name='VoiceMMode1 TX Topology' 69513 ;;
  *) sed -n '2,12p' "$0"; exit 1 ;;
esac
for c in 'RX0 Digital Volume' 'EAR PA Volume' 'ADC4 Volume' 'DEC7 Volume' 'AMIC MUX7' 'VoiceMMode1 TX Topology' 'VoiceMMode1 RX Topology'; do
  printf '%-26s %s\n' "$c" "$(amixer -c0 cget name="$c" | sed -n 's/.*: values=//p')"
done
mmcli -m any --voice-list-calls 2>/dev/null | grep -E "/Call/" || echo "no active call"
