#!/usr/bin/python3
"""Checks pocketd and dt2w on the phone itself (as root, locked, screen off, about 40 s of screen on/off).

The services are replaced for the time of the test by copies with a fake sensor reading; keys and
taps are injected into the real input devices, the screen is the real one.
"""
import glob, os, struct, subprocess, sys, tempfile, time

DPMS = "/sys/class/drm/card0-DSI-1/dpms"
USER = ["systemd-run", "--user", "-M", "toxblh@", "--quiet", "--collect", "--unit=pocketd-test"]
CTL = ["systemctl", "--user", "-M", "toxblh@"]
FAKE = '''import importlib.util
sp = importlib.util.spec_from_file_location("real", "/usr/local/lib/motiond/see.py")
real = importlib.util.module_from_spec(sp); sp.loader.exec_module(real)
parse = real.parse
class See(real.See):
    def recv(self, timeout=None):
        ev = real.See.recv(self, timeout)
        return ev and [(u, m, t, %s) for u, m, t, p in ev if m != 769 or %r != "silent"]
'''


def lit():
    return open(DPMS).read().strip() == "On"


def device(name):
    for n in glob.glob("/sys/class/input/event*/device/name"):
        if open(n).read().strip() == name:
            return os.open("/dev/input/" + n.split("/")[4], os.O_WRONLY)
    sys.exit("no " + name)


def send(fd, *events):
    for e in events:
        os.write(fd, struct.pack("llHHi", 0, 0, *e))


def watch(secs):
    """-> [(ms, lit)] changes of the screen."""
    t0, was, out = time.monotonic(), lit(), []
    while time.monotonic() - t0 < secs:
        if (now := lit()) != was:
            was = now
            out.append((round(1000 * (time.monotonic() - t0)), "on" if now else "off"))
        time.sleep(0.005)
    return out


def dark():
    if lit():
        power(); time.sleep(1.5)
    assert not lit(), "screen is still on"


def power():
    send(PWR, (1, 116, 1), (0, 0, 0)); time.sleep(0.08); send(PWR, (1, 116, 0), (0, 0, 0))


def tap():
    for i in range(2):
        send(TS, (3, 0x2f, 0), (3, 0x39, 900 + i), (3, 0x35, 540), (3, 0x36, 1000), (1, 0x14a, 1), (0, 0, 0))
        time.sleep(0.06)
        send(TS, (3, 0x2f, 0), (3, 0x39, -1), (1, 0x14a, 0), (0, 0, 0))
        time.sleep(0.1)


def case(what, got, ok):
    print("ok  " if ok else "FAIL", what, got, flush=True)
    return ok


def main():
    if lit() or b"No calls" not in subprocess.run(["mmcli", "-m", "any", "--voice-list-calls"], capture_output=True).stdout:
        sys.exit("the screen is on or there is a call: not now")
    d = tempfile.mkdtemp(prefix="pocket-test-", dir="/run")
    os.chmod(d, 0o755)
    copies = {}
    for name in ("pocketd", "dt2w"):
        copies[name] = f"{d}/{name}"
        src = open("/usr/local/bin/" + name).read()
        open(copies[name], "w").write(src.replace("/usr/local/lib/motiond", d))
    subprocess.run(CTL + ["stop", "pocketd"]); subprocess.run(["systemctl", "stop", "dt2w"])
    ok, dt = [], None

    def sensor(kind):
        nonlocal dt
        body = {"near": 'b"\\x08\\x01" if m == 769 else p', "silent": "p"}[kind]
        open(d + "/see.py", "w").write(FAKE % (body, kind))
        subprocess.run(CTL + ["stop", "pocketd-test"], stderr=subprocess.DEVNULL)
        subprocess.run(USER + ["/usr/bin/python3", copies["pocketd"]], check=True)
        if dt:
            dt.terminate(); dt.wait()
        dt = subprocess.Popen(["/usr/bin/python3", copies["dt2w"]])
        time.sleep(1.5)
    try:
        sensor("near")
        tap(); r = watch(1.5)
        ok.append(case("covered, double tap: stays off", r, not r))
        # KEY_WAKEUP past dt2w, as the touchscreen itself does after a suspend
        w = subprocess.Popen(["/usr/bin/python3", "-c", f"import runpy,time;m=runpy.run_path('{copies['dt2w']}');"
                              "f=m['make_uinput']();time.sleep(1);m['wake'](f);time.sleep(2)"])
        r = watch(3.5); w.wait()
        ok.append(case("covered, lit past dt2w: off again", r, [s for _, s in r] == ["on", "off"]))
        dark(); power(); r = watch(4)
        ok.append(case("covered, power key: stays on", r, lit()))
        dark(); subprocess.run(["runuser", "-u", "toxblh", "--", "env", "XDG_RUNTIME_DIR=/run/user/1000", "busctl", "--user",
                                "call", "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                                "org.freedesktop.Notifications", "Notify", "susssasa{sv}i", "pocket-test", "0", "",
                                "проверка pocketd", "", "0", "1", "urgency", "y", "2", "3000"], stdout=subprocess.DEVNULL)
        r = watch(4)
        ok.append(case("covered, urgent notification: stays on", r, lit()))
        dark(); sensor("silent"); tap(); r = watch(4)
        ok.append(case("silent sensor, double tap: stays on", r, lit()))
        dark()
    finally:
        subprocess.run(CTL + ["stop", "pocketd-test"], stderr=subprocess.DEVNULL)
        if dt:
            dt.terminate()
        subprocess.run(["systemctl", "start", "dt2w"]); subprocess.run(CTL + ["start", "pocketd"])
        subprocess.run(["rm", "-r", d])
    tap(); r = watch(3)
    ok.append(case("real sensor, open, double tap: stays on", r, lit()))
    dark()
    sys.exit(0 if all(ok) else 1)


PWR, TS = device("pm8941_pwrkey"), device("Synaptics S3706B")
main()
