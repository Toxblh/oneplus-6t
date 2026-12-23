cd ~/isp; gcc -O2 -w isplab.c -o isplab || exit; SE=$(media-ctl -d /dev/media0 -e "imx519 16-001a"); VI=$(media-ctl -d /dev/media0 -e msm_vfe0_video3); v4l2-ctl -d $SE -c test_pattern=2
./ispgen r0 d0 k=1 2>/dev/null; ./ispgen rg dg k=1 mods=gamma 2>/dev/null
for t in 0 g; do sudo cp r$t /sys/kernel/debug/camss/vfe0/isp_regs; sudo cp d$t /sys/kernel/debug/camss/vfe0/isp_dmi
( for x in 0 40 56 64 72 80 96 128 160 200 256 320 400 512 640 768 900 1023; do echo "solid $x $x $x $x"; echo "wait 6"; echo mean; done ) | sudo ./isplab $VI $SE 1920 1080 | tr '\n' ';'; echo; done; sudo cat /sys/kernel/debug/camss/vfe0/status | grep -E "err|frames"
