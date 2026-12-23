#!/bin/bash
# cap.sh NAME [ispgen args]: main camera -> hardware ISP -> NAME.nv12 (last frame of N=20)
cd ~/isp; name=$1; shift; W=${W:-2328} H=${H:-1746} OW=${OW:-1920} OH=${OH:-1080} N=${N:-20}; D=/sys/kernel/debug/camss/vfe0
pgrep -x camera-ppp >/dev/null && { echo "camera-ppp is running"; exit 1; }
M="media-ctl -d /dev/media0"; F=SRGGB10_1X10/${W}x$H
$M -l '"msm_csid0":1->"msm_vfe0_rdi0":0[0]' >/dev/null; for i in 1 2 3; do $M -l "\"msm_csiphy$i\":1->\"msm_csid0\":0[0]"; done >/dev/null; $M -l '"msm_csiphy0":1->"msm_csid0":0[1]' && $M -l '"msm_csid0":4->"msm_vfe0_pix":0[1]' || exit 1
SENS=$($M -e "imx519 16-001a")
for p in '"imx519 16-001a":0' '"msm_csiphy0":0' '"msm_csid0":0' '"msm_csid0":4' '"msm_vfe0_pix":0'; do $M -V "$p[fmt:$F field:none]" || echo "format $p"; done
$M -V "\"msm_vfe0_pix\":0[compose:(0,0)/${OW}x$OH]" ; $M -V "\"msm_vfe0_pix\":1[crop:(0,0)/${OW}x$OH]"
V=$($M -e msm_vfe0_video3); v4l2-ctl -d $SENS -c exposure=${EXP:-3000} -c analogue_gain=${AG:-900} 2>&1 | head -3
[ -n "$REGS" ] || ./ispgen r.bin d.bin w=$W h=$H ow=$OW oh=$OH "$@" || exit 1
printf '\xff\xff\xff\xff\0\0\0\0' | sudo tee $D/isp_regs >/dev/null; sudo cp r.bin $D/isp_regs; sudo cp d.bin $D/isp_dmi
[ -n "$FPS" ] && v4l2-ctl -d $SENS -c vertical_blanking=$(python3 -c "import re,subprocess as s;q=s.run(['v4l2-ctl','-d','$SENS','-C','horizontal_blanking,pixel_rate'],capture_output=True,text=True).stdout;d=dict(re.findall(r'(\w+): (\d+)',q));print(max(32,round(int(d['pixel_rate'])/($W+int(d['horizontal_blanking']))/$FPS)-$H))")
[ -n "$SETUP" ] && { echo $V; exit; }
v4l2-ctl -d $V --set-fmt-video=width=$OW,height=$OH,pixelformat=NV12 --get-fmt-video | grep -E "Width|Pixel|Bytes|Size"
( sleep 2; sudo cat $D/regs > regs.txt; sudo cat $D/status > st.txt ) & 
timeout ${T:-6} v4l2-ctl -d $V --stream-mmap=6 --stream-count=$N --stream-skip=${SKIP:-60} --stream-to=$name.all 2>&1 | tail -2; wait
cat st.txt; ls -la $name.all; tail -c $((OW*OH*3/2)) $name.all > $name.nv12; rm -f $name.all
sudo dmesg | tail -40 | grep -iE "camss|vfe|csid|smmu|iommu" | tail -8
