# watts of the battery: idle, ISP film, GPU film, idle. Only while nothing charges the phone.
cd ~/isp; B=/sys/class/power_supply/bq27411-0; SE=$(media-ctl -d /dev/media0 -e "imx519 16-001a"); PAT=${PAT:-1}
w() { python3 - "$1" "$2" <<'P'
import sys,time
B="/sys/class/power_supply/bq27411-0/"; r=lambda n:int(open(B+n).read()); c=lambda:[int(x) for x in open("/proc/stat").readline().split()[1:8]]
a=c(); s=[]; t=time.time()
while time.time()-t<float(sys.argv[2]): s.append(r("voltage_now")*1e-6*r("current_now")*1e-6); time.sleep(.25)
b=c(); d=[y-x for x,y in zip(a,b)]; s.sort(); print("%-8s %.2f W (median %.2f), CPU %.1f%%, GPU %s"%(sys.argv[1],sum(s)/len(s),s[len(s)//2],100*(1-(d[3]+d[4])/sum(d)),open("/sys/class/devfreq/5000000.gpu/cur_freq").read().strip()))
P
}
F=${F:-30}; w idle 7
v4l2-ctl -d $SE -c test_pattern=$PAT; V=$(SETUP=1 OH=1088 FPS=$F ./cap.sh x mods=lsc+cc+tone 2>/dev/null | tail -1); ./ispfilm $V 12 $F /tmp/isp$F.h264 & sleep 3; w isp 8; wait
[ $F = 60 ] && K=1 || K=0; ( cd ~/git/camera-ppp-op6t; ./build/film /tmp/gpu$F.mp4 11 0 $K 1 2>&1 | grep -E "ms per|dropped" ) & sleep 5; w gpu 8; wait; w idle 6
v4l2-ctl -d $SE -c test_pattern=0
