#!/bin/sh
# Start and stop PIX, RDI0 and RDI1 of VFE0 in every order, then look for errors in dmesg. Needs patch 0010 and ~/isp/{pd,cap}.sh.
# On the phone, next to vfe-lines.c: sh vfe-lines.sh [rounds, 10]        about 7 s a round
cd "$(dirname "$0")" || exit 2; H=$PWD; N=${1:-10}; MC='sudo -n media-ctl -d /dev/media0'
for n in 0 1 3; do sudo -n fuser /dev/video$n 2>/dev/null && { echo "the camera is busy"; exit 2; }; done
gcc -O2 -Wall -o vfe-lines vfe-lines.c || exit 2
trap '$MC -r' EXIT
sh ~/isp/pd.sh >/dev/null 2>&1; (cd ~/isp; SETUP=1 OW=1920 OH=1080 ./cap.sh x mods=lsc+cc+tone >/dev/null 2>&1)
$MC -l '"msm_csid0":1->"msm_vfe0_rdi0":0[1],"msm_csid0":2->"msm_vfe0_rdi1":0[1],"msm_csid0":4->"msm_vfe0_pix":0[1]'
f() { sudo -n v4l2-ctl -d "$($MC -e $1)" --set-subdev-fmt pad=$2,width=2328,height=1746,code=$3 >/dev/null; }
f msm_csid0 1 0x300f; f msm_vfe0_rdi0 0 0x300f; f msm_csid0 2 0x8002; f msm_vfe0_rdi1 0 0x8002
for v in 0,2328,1746,pRAA 1,2328,1746,Y10P 3,1920,1080,NV12; do IFS=, read -r n w h p <<EOF
$v
EOF
v4l2-ctl -d /dev/video$n --set-fmt-video=width=$w,height=$h,pixelformat=$p; done
since=$(cut -d' ' -f1 /proc/uptime); bad=0
for i in $(seq $N); do
	# sNN: nobody takes the frames, so the queue of the driver is empty at the stop: this is what broke the count of buffers
	for o in "+0 +3 +1 w2$i s4$((i % 10)) -1 -3 -0" "+0 +3 +1 w21$i -0 s3$((i % 10)) -3 -1" "+0 +3 +1 w20$i -3 s4$((i % 10)) -1 -0" \
		 "+1 +0 w20$i -1 w5$i +1 w200 s4$((i % 10)) -0 w50 +0 w200 -1 -0" "+3 +1 +0 w20$i s2$((i % 10)) -1 +1 w200 -0 -1 -3"; do
		sudo -n "$H/vfe-lines" $o || bad=1
	done
done
sudo -n dmesg | awk -F'[][ ]+' -v u="$since" '$2 > u' | grep -E 'WARNING: |driver bug|unmapped|reg update timeout|reset timeout|PIX error|no end of frame|Failed|stop failed|arm-smmu' && bad=1
[ $bad = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
