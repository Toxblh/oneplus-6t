"""GNSS gain and satellites in three timed phases: held, bent, lying. No coordinates. Root, on the phone."""
import sys; sys.path.insert(0,"/home/toxblh/tuner-gnss")
import socket,time,re,subprocess
from gnss import Loc,tlv
T0=int(sys.argv[1]); run=lambda *a: subprocess.run(a,capture_output=True,text=True).stdout
time.sleep(max(0,T0-15-time.time()))
run("mmcli","-m","any","--location-enable-gps-raw","--location-enable-gps-nmea"); time.sleep(2)
s=socket.socket(42,2); l=Loc(s)
try:
    l.call(0x3e,tlv(1,"I",0x3ffff)); last=None
    while time.time()<T0+215:
        t=run("mmcli","-m","any","--location-get"); m=re.search(r"\$PQWM1,([^*\s]*)",t); f=m[1].split(",") if m else []
        x=time.time()-T0; ph="pre" if x<0 else "held" if x<60 else "bent" if x<150 else "lying"
        sv=[]
        for sysn,q in re.findall(r"\$(GP|GL|GA|PQ)GSV,\d,\d,\d+,([^*]*)",t):
            q=q.split(",")
            for i in range(0,len(q)-3,4):
                if q[i] and q[i+3].isdigit(): sv.append("%s%s:%s"%(sysn,q[i],q[i+3]))
        fix=re.search(r"\$G[PN]GSA,.,(\d)",t); w=re.search(r"signal:\s+(\S+) \[([^\]]*)\]",run("iw","dev","wlan0","station","dump"))
        if f!=last and len(f)>16: print(time.strftime("%H:%M:%S"),ph,"PGA",f[8],"BP",f[9],"fix",fix[1] if fix else "-","wifi",(w[2] if w else "-").replace(" ",""),"sv"," ".join(sv),flush=True)
        last=f; time.sleep(0.7)
finally:
    l.call(0x3e,tlv(1,"I",0xd)); run("mmcli","-m","any","--location-disable-gps-raw","--location-disable-gps-nmea")
