cd ~/isp; D=/sys/kernel/debug/camss/vfe0; SE=$(media-ctl -d /dev/media0 -e "imx519 16-001a"); v4l2-ctl -d $SE -c test_pattern=1
SETUP=1 OW=${OW:-1920} OH=${OH:-1080} FPS=30 ./cap.sh x mods=lsc+cc+tone >/tmp/setup.log 2>&1; F=SRGGB10_1X10/2328x1746
media-ctl -d /dev/media0 -l '"msm_csid0":1->"msm_vfe0_rdi0":0[1]'; for p in '"msm_csid0":1' '"msm_vfe0_rdi0":0'; do media-ctl -d /dev/media0 -V "$p[fmt:$F field:none]"; done
R=$(media-ctl -d /dev/media0 -e msm_vfe0_video0); V=$(media-ctl -d /dev/media0 -e msm_vfe0_video3)
v4l2-ctl -d $R --set-fmt-video=width=2328,height=1746,pixelformat=pRAA; v4l2-ctl -d $V --set-fmt-video=width=${OW:-1920},height=${OH:-1080},pixelformat=NV12
one() { timeout 8 v4l2-ctl -d $1 --stream-mmap=6 --stream-count=$2 --stream-to=$3 2>/tmp/o$4; echo "$4 rc $? $(tr '\r' '\n' < /tmp/o$4 | grep -oE '[0-9.]+ fps' | tr '\n' ' ')"; }
echo "RAW first:"; one $R 100 /dev/null raw & sleep .7; one $V 45 /dev/null nv; wait; sudo cat $D/status | grep -E "state|frames|errors"
echo "NV12 first:"; one $V 100 /dev/null nv & sleep .7; one $R 45 /dev/null raw; wait; sudo cat $D/status | grep -E "state|frames|errors"
sudo dmesg | grep -iE "camss|vfe|csid|smmu|WARN" | tail -5; v4l2-ctl -d $SE -c test_pattern=0; media-ctl -d /dev/media0 -l '"msm_csid0":4->"msm_vfe0_pix":0[0]'
