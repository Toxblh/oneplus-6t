#!/usr/bin/env python3
"""One sleep experiment on the OnePlus 6T: go down again after every wakeup until the time is over, then report
who woke the phone, how long each processor and the SoC slept, what Linux still asks of the RPMh, and the drain.

  systemd-run --unit=sleep-exp -p StandardOutput=file:/home/toxblh/sleep-exp.txt python3 /path/sleep-exp.py 120

Root, screen off, cable out. It cuts the network, hence the unit of its own. 60-120 s show the wakeups and the
deep sleep; the gauge counts whole mAh, so the drain needs 1800 s. --dry goes through everything without sleeping."""
import glob, os, re, subprocess as sp, sys, time
D = "/sys/kernel/debug/"; T = "/sys/kernel/tracing/"; I = T + "instances/slpexp/"; RTC = "/sys/class/rtc/rtc0/"
SYNC = "/sys/devices/platform/soc@0/100000.clock-controller/state_synced"

def R(p):
    try: return open(p).read().strip()
    except OSError: return ""
def W(p, s):
    f = os.open(p, os.O_WRONLY | os.O_APPEND)
    try: os.write(f, s.encode())
    finally: os.close(f)
def sh(c): return sp.run(c, shell=True, capture_output=True, text=True).stdout
def stats():
    d = {}
    for f in ("aosd", "cxsd", "adsp", "cdsp", "modem", "slpi"):
        v = dict(l.split(": ") for l in R(D + "qcom_stats/" + f).splitlines() if ": " in l)
        c, e, x, a = (int(v.get(k, 0)) for k in ("Count", "Last Entered At", "Last Exited At", "Accumulated Duration"))
        d[f] = c, a, e > x
    return d
def domains(): return {p.split("/")[-2]: float(R(p).split()[0]) / 1e3 for p in glob.glob(D + "pm_genpd/*/total_idle_time") if R(p)}
def irqs():
    d = {}
    for l in R("/proc/interrupts").splitlines()[1:]:
        f = l.split(); k = [x for x in f[1:9] if x.isdigit()]
        d[f[0].rstrip(":")] = sum(map(int, k)), " ".join(f[1 + len(k):])[-50:]
    return d
def clocks():
    """clocks that are on: {name: enable count}"""
    return {m[1]: int(m[2]) for m in re.finditer(r"^ *(\S+) +(\d+) +\d+ +\d+ +\d+ ", R(D + "clk/clk_summary"), re.M) if int(m[2])}
def names():
    """RPMh address -> name, from the command db"""
    return {int(a, 16): n for a, n in re.findall(r"(0x[0-9a-f]+): (\S+)", R(D + "cmd-db"))}
def vote(a, v, db):
    """a sleep vote in words; None if it asks for nothing"""
    n = db.get(a) or "%s+%d" % (db.get(a & ~0xff, hex(a)), a & 0xff)
    if a >> 16 == 5:  # bandwidth: bit 29 valid, 14-27 average, 0-13 peak
        return None if not v & 0x0fffffff else "%s avg %d peak %d" % (n, v >> 14 & 0x3fff, v & 0x3fff)
    return "%s = %d" % (n, v) if v else None

def votes(txt, db):
    """debugfs rpmh_sleep_votes (kernel patch 0075) -> (what is asked for in sleep, active votes that stay because nobody set a sleep one)"""
    ask, stay = [], []
    for l in txt.splitlines():
        a, s, w = (int(x, 16) for x in l.split())
        if s == 0xffffffff: stay.append(vote(a, w, db) if w != s else None)
        else: ask.append(vote(a, s, db))
    return list(filter(None, ask)), list(filter(None, stay))

def main():
    n = int(sys.argv[1]); dry = "--dry" in sys.argv; assert 5 <= n <= 7200
    B = glob.glob("/sys/class/power_supply/bq27*")[0]; bat = lambda: int(R(B + "/charge_now")) / 1e3
    boot = lambda: time.clock_gettime(time.CLOCK_BOOTTIME); rtc = lambda: int(R(RTC + "since_epoch"))
    if not dry:
        if R(glob.glob("/sys/class/backlight/*")[0] + "/bl_power") == "0": sys.exit("switch the screen off first")
        if re.search("ringing|dialing|active|held|waiting", sh("mmcli -m any --voice-list-calls")): sys.exit("call")
    wifi = sh("nmcli radio wifi").strip(); alarm = R(RTC + "wakealarm"); rows = []; err = None
    gps = sorted(set(re.findall(r"gps-(?:raw|nmea)", "".join(l for l in sh("mmcli -m any --location-status").splitlines() if "enabled:" in l))))
    if alarm and int(alarm) < rtc() + n + 60: sys.exit("the alarm clock rings during the test")
    try:
        os.makedirs(I, exist_ok=True); W(I + "trace_clock", "boot"); W(I + "buffer_size_kb", "2048")
        W(T + "kprobe_events", "p:slpexp/irqwake pm_system_irq_wakeup irq=%x0:u32\n")
        ev = ("slpexp/irqwake", "power/wakeup_source_activate", "rpmh/rpmh_send_msg")
        W(I + "events/rpmh/rpmh_send_msg/filter", "state == 0")  # the sleep set only
        if not dry:
            try: W(SYNC, "1")
            except OSError: pass  # done already
            sh("systemctl freeze ca-watch.service; nmcli radio wifi off")
            for g in gps: sh("mmcli -m any --location-disable-" + g)
            time.sleep(6)
        for e in ev: W(I + "events/" + e + "/enable", "1")
        s, d, i, c, b, t0, m0 = stats(), domains(), irqs(), clocks(), bat(), boot(), time.monotonic(); end = rtc() + n
        while rtc() < end - 1:
            W(RTC + "wakealarm", "0"); W(RTC + "wakealarm", str(end)); t, m, i1 = boot(), time.monotonic(), irqs(); err = ""
            try:
                if dry: time.sleep(min(5, n))
                else: W("/sys/power/state", "freeze")
            except OSError as e: err = str(e)
            slept = boot() - t - (time.monotonic() - m); i2 = irqs()
            rows.append((t, slept, err)); time.sleep(2)  # let the message that woke us be handled
        s2, d2, i2, c2, b2, t2, m2 = stats(), domains(), irqs(), clocks(), bat(), boot(), time.monotonic()
        for e in ev: W(I + "events/" + e + "/enable", "0")
        log = R(I + "trace")
    finally:
        W(RTC + "wakealarm", "0")
        if alarm and int(alarm) > rtc(): W(RTC + "wakealarm", alarm)
        if not dry:
            for g in gps: sh("mmcli -m any --location-enable-" + g)
            sh("systemctl thaw ca-watch.service" + ("; nmcli radio wifi on" if wifi == "enabled" else ""))
        for e in glob.glob(I + "events/slpexp/irqwake/enable") + glob.glob(I + "events/rpmh/rpmh_send_msg/enable"): W(e, "0")
        try: os.rmdir(I); W(T + "kprobe_events", "-:slpexp/irqwake\n")
        except OSError as e: print("trace not removed:", e)
    dt, sl = t2 - t0, (t2 - t0) - (m2 - m0)
    print("%s, %.0f s: asleep %.1f s in %d sleeps%s" % (os.uname().release, dt, sl, len(rows), " (DRY RUN)" if dry else ""))
    print("battery %.0f -> %.0f mAh, %.0f mA on average%s" % (b, b2, (b - b2) * 3600 / dt, "" if dt > 1200 else " (too short to trust)"))
    wake = [(float(m[1]), int(m[2])) for m in re.finditer(r"([\d.]+): irqwake: .*irq=(\d+)", log)]
    src = [(float(m[1]), m[2]) for m in re.finditer(r"([\d.]+): wakeup_source_activate: (\S+)", log)]
    for t, x, e in rows:
        near = lambda l: [v for u, v in l if t < u < t + x + 2.5]
        print("  slept %6.1f s %s irq: %s; sources: %s" % (x, e, ", ".join("%d %s" % (q, i2.get(str(q), (0, "?"))[1]) for q in dict.fromkeys(near(wake))) or "-",
                                                             ", ".join(dict.fromkeys(near(src))) or "-"))
    for k in s: print("%-6s +%d sleeps, %.1f s, asleep now: %s" % (k, s2[k][0] - s[k][0], (s2[k][1] - s[k][1]) / 19.2e6, s2[k][2]))
    up = m2 - m0  # genpd counts in a clock that stands still in sleep
    print("domains on for more than 10%% of the %.0f s awake:" % up, ", ".join("%s %.0f s" % (k, up - (d2[k] - d.get(k, 0))) for k in d2 if d2[k] - d.get(k, 0) < .9 * up and "cpu" not in k) or "none")
    last = {}
    for m in re.finditer(r"\[sleep\].*addr: (0x[0-9a-f]+) data: (0x[0-9a-f]+)", log): last[int(m[1], 16)] = int(m[2], 16)
    db = names(); f = D + "rpmh_sleep_votes"
    if os.path.exists(f):
        ask, stay = votes(R(f), db)
        print("ASKED FOR IN THE LAST SLEEP (cx.lvl keeps cxsd at 0, xo.lvl and *clka* aosd):", "; ".join(ask) or "nothing")
        print("active votes that stay in sleep:", "; ".join(stay) or "none")
    print("sleep votes written, the time awake included: %d; not zero:" % len(last), "; ".join(filter(None, (vote(a, v, db) for a, v in sorted(last.items())))) or "none")
    print("clocks leaked over the test:", ", ".join("%s +%d" % (k, c2[k] - c.get(k, 0)) for k in c2 if c2[k] > c.get(k, 0)) or "none")

if __name__ == "__main__":
    assert vote(0x50000, 0x601e0578, {0x50000: "MC0"}) == "MC0 avg 120 peak 1400" and vote(0x50000, 0x60000000, {}) is None
    assert votes("0x30000 0x3 0x3\n0x30080 0x0 0x3\n0x42404 0xffffffff 0x1", {0x30000: "cx.lvl", 0x42400: "ldoa26"}) == (["cx.lvl = 3"], ["ldoa26+4 = 1"])
    assert vote(0x42404, 1, {0x42400: "ldoa26"}) == "ldoa26+4 = 1"
    main()
