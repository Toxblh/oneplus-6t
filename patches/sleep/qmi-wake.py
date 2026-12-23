#!/usr/bin/env python3
"""Which QMI messages arrive from the modem (they wake the phone from s2idle), next to the suspend times.
qmi-wake.py start | stop   (root). Prints: boot time, slept?, service, message id, kind, size."""
import os, re, socket, struct, sys
T = "/sys/kernel/tracing/"; I = T + "instances/qmiwake/"
def w(p, s):
    f = os.open(p, os.O_WRONLY | os.O_APPEND)  # open(p, "a") seeks, tracefs refuses; "w" would drop the probes of others
    os.write(f, (s + "\n").encode()); os.close(f)
if sys.argv[1] == "start":
    # x1: data, x2: length; words 0-3 cover both header versions, then the QMI header after 32 or 16 bytes
    w(T + "kprobe_events", "p:qmiwake/post qrtr_endpoint_post len=%x2:u32 hd=+0(%x1):x32[12]")
    os.makedirs(I, exist_ok=True); w(I + "trace_clock", "boot"); w(I + "buffer_size_kb", "1024")
    for e in ("qmiwake", "power/suspend_resume"): w(I + "events/" + e + "/enable", "1")
    sys.exit()
w(I + "tracing_on", "0")
svc = {}  # (node, port) -> QMI service number, asked from the name service like qrtr-lookup does
with socket.socket(socket.AF_QIPCRTR, socket.SOCK_DGRAM) as k:
    k.settimeout(1); k.sendto(struct.pack("<5I", 10, 0, 0, 0, 0), (k.getsockname()[0], 0xfffffffe))
    while True:
        cmd, sv, ins, node, port = struct.unpack("<5I", k.recv(20))
        if not sv: break
        svc[node, port] = "service %d node %d" % (sv, node)
for l in open(I + "trace"):
    m = re.search(r"([\d.]+): (\w+): (.*)", l)
    if not m or l[0] == "#": continue
    t, ev, a = m.groups()
    if ev == "suspend_resume":
        if "timekeeping_freeze" in a or "machine_suspend" in a: print(t, "-- sleep" if "begin" in a else "-- awake")
        continue
    h = [int(x, 16) for x in re.findall(r"0x[0-9a-f]+", a.split("hd=")[1])]
    if h[0] & 0xff == 1: typ, src, q = h[1], (h[2], h[3]), h[8:]
    else: typ, src, q = h[0] >> 8 & 0xff, (h[2] & 0xffff, h[2] >> 16), h[4:]
    if typ != 1: print(t, "qrtr control", typ, src); continue
    kind = {0: "request", 2: "response", 4: "INDICATION"}.get(q[0] & 0xff, "?")
    print(t, svc.get(src, src), "msg 0x%04x" % ((q[0] >> 24) | (q[1] & 0xff) << 8), kind, re.search(r"len=(\S+)", a)[1])
for e in ("qmiwake", "power/suspend_resume"): w(I + "events/" + e + "/enable", "0")
os.rmdir(I); w(T + "kprobe_events", "-:qmiwake/post")
