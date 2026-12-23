"""Keep every constellation's NMEA on while GPS is on: ModemManager asks the modem for GPS sentences only.
Logs fix mode and satellites with a signal to the journal every 10 s, never coordinates. Root, on the phone."""
import sys; sys.path.insert(0, "/home/toxblh/tuner-gnss")
import re, socket, subprocess, time
from gnss import Loc, tlv


def summary(t):
    fix = max(re.findall(r"\$..GSA,.,(\d)", t), default="-")
    sv = {}
    for s, q in re.findall(r"\$(..)GSV,\d+,\d+,\d+,([^*\r\n]*)", t):
        q = q.split(",")
        for i in range(0, len(q) - 3, 4):
            if q[i] and q[i + 3].isdigit():
                sv.setdefault(s, set()).add(f"{q[i]}:{q[i + 3]}")
    return f"fix {fix} " + " ".join(f"{s}[{' '.join(sorted(v))}]" for s, v in sorted(sv.items()))


assert summary("$GPGSA,A,3,1*0\n$GLGSV,1,1,1,65,10,20,30*0\n$GPGSV,1,1,2,01,1,2,,02,3,4,25*0") == "fix 3 GL[65:30] GP[02:25]"
mm = lambda *a: subprocess.run(["mmcli", "-m", "any", *a], capture_output=True, text=True).stdout
if __name__ == "__main__":
    l = Loc(socket.socket(42, 2))
    while True:     # ModemManager sets its own mask each time GPS is turned on
        if "gps-nmea" in mm("-K", "--location-status").split("modem.location.enabled", 1)[-1]:
            l.call(0x3e, tlv(1, "I", 0x3ffff))
            print(summary(mm("--location-get")), flush=True)
        time.sleep(10)
