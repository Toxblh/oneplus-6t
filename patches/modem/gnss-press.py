import sys; sys.path.insert(0,"/home/toxblh/tuner-gnss")
import socket,time,re,subprocess
from gnss import Loc,tlv
run=lambda *a: subprocess.run(a,capture_output=True,text=True).stdout
run("mmcli","-m","any","--location-enable-gps-raw","--location-enable-gps-nmea"); time.sleep(2)
s=socket.socket(42,2); l=Loc(s)
try:
    l.call(0x3e,tlv(1,"I",0x3ffff)); last=None
    end=time.monotonic()+42
    while time.monotonic()<end:
        t=run("mmcli","-m","any","--location-get"); m=re.search(r"\$PQWM1,([^*\s]*)",t); f=m[1].split(",") if m else []
        w=re.search(r"signal:\s+(\S+) \[([^\]]*)\]",run("iw","dev","wlan0","station","dump"))
        g=[int(x) for q in re.findall(r"\$GPGSV,\d,\d,\d+,([^*]*)",t) for x in q.split(",")[3::4] if x.isdigit()]
        new=f!=last; last=f
        if len(f)>16: print(time.strftime("%H:%M:%S"),"PGA",f[8],"BP",f[9],"jam",f[13],"wifi",w[2] if w else "-","sv",sorted(g)[-4:],"" if new else "(old)",flush=True)
        time.sleep(0.7)
finally:
    l.call(0x3e,tlv(1,"I",0xd)); run("mmcli","-m","any","--location-disable-gps-raw","--location-disable-gps-nmea")
