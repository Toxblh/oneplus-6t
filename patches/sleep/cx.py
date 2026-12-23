"""One s2idle with Wi-Fi off and an RTC alarm: how long each power domain, clock and remote processor slept.
Run as root in its own unit, it cuts the network: systemd-run --unit=ag-sleep python3 cx.py 40"""
import glob, os, subprocess as sp, sys, time
n = int(sys.argv[1]); D = "/sys/kernel/debug/"
def R(p):
    try: return open(p).read().strip()
    except OSError: return ""
def stats():
    d = {}
    for f in ("aosd", "cxsd", "adsp", "cdsp", "modem", "slpi"):
        v = dict(l.split(": ") for l in R(D + "qcom_stats/" + f).splitlines() if ": " in l)
        c, e, x, a = (int(v.get(k, 0)) for k in ("Count", "Last Entered At", "Last Exited At", "Accumulated Duration"))
        d[f] = c, a, e > x
    return d
def idle(): return {os.path.basename(p): float(R(p + "/total_idle_time").split()[0] or 0) / 1e3 for p in glob.glob(D + "pm_genpd/*") if os.path.isdir(p)}
def irqs():
    d = {}
    for l in R("/proc/interrupts").splitlines()[1:]:
        f = l.split(); k = [x for x in f[1:9] if x.isdigit()]; d[f[0] + " " + " ".join(f[1 + len(k):])[-50:]] = sum(map(int, k))
    return d
B = glob.glob("/sys/class/power_supply/bq27*")[0]
bat = lambda: (R(B + "/charge_now"), R(B + "/current_now"))
A = "/sys/class/rtc/rtc0/wakealarm"
if "active" in sp.run("mmcli -m any --voice-list-calls", shell=True, capture_output=True, text=True).stdout: sys.exit("call")
if os.path.exists("clkfix/op6t_quatclk.ko"):
    a = stats()["adsp"]; time.sleep(5); b = stats()["adsp"]
    sp.run("insmod clkfix/op6t_quatclk.ko; dmesg | grep quatclk | tail -1", shell=True); time.sleep(5)
    print("adsp sleeps in 5 s: %d, after the speaker clock is off: %d" % (b[0] - a[0], stats()["adsp"][0] - b[0]), flush=True)
wifi = sp.run("nmcli radio wifi", shell=True, capture_output=True, text=True).stdout.strip()
try:
    sp.run("nmcli radio wifi off", shell=True); time.sleep(6)
    for w in range(100):
        if R("/sys/bus/platform/devices/1d84000.ufshc/power/runtime_status") == "suspended": break
        time.sleep(.1)
    open(A, "w").write("0"); open(A, "w").write("+%d" % n)
    s, d, i, b, m, bt = stats(), idle(), irqs(), bat(), time.monotonic(), time.clock_gettime(time.CLOCK_BOOTTIME)
    err = None
    try:
        with open("/sys/power/state", "w") as f: f.write("freeze")
    except OSError as e: err = e
    m2, bt2 = time.monotonic(), time.clock_gettime(time.CLOCK_BOOTTIME)
    s2, d2, i2, b2 = stats(), idle(), irqs(), bat()
    print("err", err, "asleep %.1f of %.1f s" % ((bt2 - bt) - (m2 - m), bt2 - bt), "alarm", R(A) or "fired", "battery", b, b2)
    for k in s: print("%-6s +%d, %.1f s, asleep now: %s" % (k, s2[k][0] - s[k][0], (s2[k][1] - s[k][1]) / 19.2e6, s2[k][2]))
    print("domains off for less than 90%:", ", ".join("%s %.1f" % (k, d2[k] - d[k]) for k in d2 if d2[k] - d[k] < .9 * (bt2 - bt)))
    print("irqs:", sorted(((i2[k] - i.get(k, 0), k) for k in i2 if i2[k] != i.get(k, 0)), reverse=True)[:14])
finally:
    open(A, "w").write("0")
    if wifi == "enabled": sp.run("nmcli radio wifi on", shell=True)
