"""Suspend once with an RTC alarm; report real sleep time and which IRQs/wakeup sources fired."""
import time,glob,sys,subprocess as sp
n=int(sys.argv[1]); R=lambda p:open(p).read().strip()
def irqs():
    d={}
    for l in open("/proc/interrupts").read().splitlines()[1:]:
        f=l.split(); k=[x for x in f[1:9] if x.isdigit()]; d[f[0]+" "+" ".join(f[1+len(k):])[-60:]]=sum(map(int,k))
    return d
def ws(): return {R(w+"/name")+"@"+w[-3:]:(int(R(w+"/active_count")),int(R(w+"/wakeup_count"))) for w in glob.glob("/sys/class/wakeup/*")}
def st(): return {k:R("/sys/kernel/debug/qcom_stats/"+k).split("\n")[0] for k in("cxsd","aosd")}
def s2(): return [R(f"/sys/devices/system/cpu/cpu{c}/cpuidle/state1/s2idle/usage") for c in range(8)]
A="/sys/class/rtc/rtc0/wakealarm"
time.sleep(4); open(A,"w").write("0"); open(A,"w").write("+%d"%n)
i,w,m,b=irqs(),ws(),time.monotonic(),time.clock_gettime(time.CLOCK_BOOTTIME); err=None
open("/dev/kmsg","w").write("slp: begin\n")
try:
    with open("/sys/power/state","w") as f: f.write("freeze")
except OSError as e: err=e
m2,b2=time.monotonic(),time.clock_gettime(time.CLOCK_BOOTTIME)
i2,w2=irqs(),ws(); open("/dev/kmsg","w").write("slp: end\n")
print("err",err,"boottime %.2f monotonic %.2f asleep %.2f"%(b2-b,m2-m,(b2-b)-(m2-m)))
print("wakeup:",{k:(v,w2[k]) for k,v in w.items() if w2.get(k)!=v})
print("irqs:",sorted(((i2[k]-i.get(k,0),k) for k in i2 if i2[k]!=i.get(k,0)),reverse=True)[:30])
print("stats",st(),"s2idle",s2()); print("alarm left:",R(A) or "fired")
