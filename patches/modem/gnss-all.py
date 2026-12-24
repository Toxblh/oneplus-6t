"""Keep every constellation's NMEA on while GPS is on, and help the modem find the first fix: predicted orbits (XTRA),
UTC, the last satellite fix and, if that is old, the rough place GeoClue has, given over QMI LOC when GPS is turned on. ModemManager keeps its own session.
Journal: fix mode, satellites, what was given, time to first fix; never coordinates. Root, on the phone.
No hints: touch /var/lib/gnss-assist/off"""
import sys; sys.path.insert(0, "/home/toxblh/tuner-gnss")
import ctypes, json, os, re, select, socket, struct, subprocess, time
from pathlib import Path
from gnss import Loc, tlv

DIR = Path("/var/lib/gnss-assist")
OFF, NOPOS, XTRA, FIX = DIR / "off", DIR / "no-position", DIR / "xtra.bin", DIR / "last-fix.json"
DAY = 86400
RETRY = 4 * 3600                      # between downloads, whether they worked or not
MIN_M, CAP_M, MAX_AGE = 1000, 150_000, 3 * DAY  # 150 km: half a code millisecond; beyond it the hint stops helping
SPEED = 15                            # m/s the owner may have moved away since the last fix
MAX_HDOP = 5
CELL_M, NET_MAX_M, NET_WAIT = 3000, 5000, 15      # GeoClue: a cell mast's 250 m is optimistic; worse than 5 km may be a guess by IP
NEIGHBORHOOD = 5                      # GeoClue starts GPS only for level 8 (EXACT), so asking cannot turn GPS on
HOME = Path("/home/toxblh")
ERRORS = RuntimeError, OSError, ValueError, KeyError, struct.error
log = lambda *a: print(*a, flush=True)
mm = lambda *a: subprocess.run(["mmcli", "-m", "any", *a], capture_output=True, text=True).stdout


def summary(t):
    fix = max(re.findall(r"\$..GSA,.,(\d)", t), default="-")
    sv = {}
    for s, q in re.findall(r"\$(..)GSV,\d+,\d+,\d+,([^*\r\n]*)", t):
        q = q.split(",")
        for i in range(0, len(q) - 3, 4):
            if q[i] and q[i + 3].isdigit():
                sv.setdefault(s, set()).add(f"{q[i]}:{q[i + 3]}")
    return f"fix {fix} " + " ".join(f"{s}[{' '.join(sorted(v))}]" for s, v in sorted(sv.items()))


def degrees(v, half):
    head, minutes = v[:v.index(".") - 2], v[v.index(".") - 2:]
    return round((int(head) + float(minutes) / 60) * (-1 if half in "SW" else 1), 6)


def positions(t, now):
    """GGA sentences with coordinates, at most 30 s old: (quality, satellites, hdop, lat, lon)."""
    for g in re.findall(r"\$..GGA,([^*\r\n]*)", t):
        g = g.split(",")
        try:
            sec = int(g[0][:2]) * 3600 + int(g[0][2:4]) * 60 + float(g[0][4:])
            if abs((now - sec + DAY / 2) % DAY - DAY / 2) <= 30:    # ModemManager keeps old sentences
                yield int(g[5]), int(g[6] or 0), float(g[7] or 99), degrees(g[1], g[2]), degrees(g[3], g[4])
        except (ValueError, IndexError):
            pass


def real_fix(t, now, hints=()):
    """A fix made from satellites, not our own hint handed back."""
    if not re.search(r"\$..GSA,.,[23]", t):
        return None
    return next((p for p in positions(t, now) if p[0] in (1, 2, 3, 4, 5) and p[1] >= 4 and p[2] <= MAX_HDOP
                 and not same(p[3:], hints)), None)


def same(p, hints):
    return any(abs(p[0] - h[0]) < 2e-6 and abs(p[1] - h[1]) < 2e-6 for h in hints)


def radius(age):
    """Uncertainty of a fix this old, metres; None: too old, or from the future."""
    return min(MIN_M + SPEED * age, CAP_M) if 0 <= age <= MAX_AGE else None


def network_radius(acc, age):
    """Uncertainty to give the modem for a GeoClue answer, metres; None: not good enough."""
    r = max(CELL_M, acc) + SPEED * max(0, age)
    return r if acc > 0 and r <= NET_MAX_M else None


def ask_geoclue():
    """Prints each place GeoClue has as JSON until killed. Runs as the phone's user: GeoClue wants that user's agent (phosh)."""
    import gi
    gi.require_version("Geoclue", "2.0")
    from gi.repository import Geoclue, GLib

    def show(client, *_):
        p = client.get_location().props
        print(json.dumps([p.latitude, p.longitude, p.accuracy, p.timestamp.unpack()[0]]), flush=True)
    client = Geoclue.Simple.new_sync("gnss-all", NEIGHBORHOOD, None)
    client.connect("notify::location", show)
    show(client)
    GLib.MainLoop().run()


def clock_error():
    """The kernel's own bound on the clock error in ms, at least 1 s; None while not synchronized."""
    tx = ctypes.create_string_buffer(256)       # struct timex: modes 0 only reads
    if ctypes.CDLL(None).adjtimex(tx) in (-1, 5):
        return None
    return max(1000, struct.unpack_from("<q", tx, 24)[0] // 1000 + 100)


def validity(l):
    """When the modem's predicted orbits end, unix time; 0 if it has none."""
    start, hours = struct.unpack("<QH", l.call(0x37).get(16, bytes(10)))
    return start + hours * 3600 if hours else 0


def give_xtra(l):
    """Unless the modem has this file already: it covers 7 days from less than a day before the download."""
    if not XTRA.exists() or validity(l) >= XTRA.stat().st_mtime + 6 * DAY:
        return
    data = XTRA.read_bytes()
    parts = [data[i:i + 1024] for i in range(0, len(data), 1024)]
    for i, p in enumerate(parts, 1):    # 0xa7: this modem answers "not supported" to the older 0x35
        l.call(0xa7, tlv(1, "I", len(data)) + tlv(2, "H", len(parts)) + tlv(3, "H", i)
               + struct.pack("<BHH", 4, len(p) + 2, len(p)) + p)


def trusted(url):
    return re.fullmatch(r"https://[a-z0-9]+\.(xtracloud|izatcloud)\.net/[A-Za-z0-9_]+\.bin", url)


def download(l):
    raw, part = l.call(0x36).get(17, b"\0")[1:], DIR / "xtra.part"
    while raw:
        url, raw = raw[1:1 + raw[0]].decode("ascii", "replace"), raw[1 + raw[0]:]
        if trusted(url) and not subprocess.run(["curl", "-qfsS", "--proto", "=https", "-m", "20", "--max-filesize",
                                                "1000000", "-o", part, url]).returncode and part.stat().st_size > 10000:
            part.replace(XTRA)
            return True
    return False


class Session:
    """One stretch of GPS being on."""
    def __init__(self):
        self.t0, self.given, self.failed, self.hints, self.ttff, self.saved = boot(), {}, {}, [], None, 0
        self.geoclue = None
        self.todo = {} if OFF.exists() else {"orbits": self.orbits, "time": self.utc, "position": self.position,
                                                "network position": self.network}
        log("GPS on" + (", hints are switched off" if OFF.exists() else ""))

    def orbits(self, l):
        give_xtra(l)
        return f"valid for {(validity(l) - time.time()) / 3600:.0f} h"

    def utc(self, l):
        unc = clock_error()
        l.call(0x38, tlv(1, "Q", time.time_ns() // 1_000_000) + tlv(2, "I", unc))
        return f"±{unc} ms"

    def place(self, l, lat, lon, r):
        self.hints.append((lat, lon))   # before the call: it may be accepted even if the answer is lost
        l.call(0x39, tlv(16, "d", lat) + tlv(17, "d", lon) + tlv(18, "f", r) + tlv(19, "B", 68) + tlv(29, "I", 6))

    def last(self):
        """The last satellite fix: (place, radius, age); None if there is none or it is too old."""
        if not FIX.exists():
            return None
        f = json.loads(FIX.read_text())
        age = time.time() - f["time"]
        return radius(age) and ((f["lat"], f["lon"]), radius(age), age)

    def position(self, l):
        if NOPOS.exists() or not (last := self.last()):
            return "none"
        self.place(l, *last[0], last[1])
        return f"±{last[1] / 1000:.0f} km, {last[2] / 3600:.1f} h old"

    def network(self, l):
        """None: no answer yet."""
        if not self.geoclue:
            if NOPOS.exists() or (last := self.last()) and last[1] <= NET_MAX_M:
                return "not needed"
            owner = HOME.stat()
            # Runs until GPS is off: when the last client leaves, GeoClue 2.8.2 resets ModemManager's location sources
            # to its own set, and that turns off GPS that GPS Test turned on.
            self.geoclue = subprocess.Popen([sys.executable, __file__, "geoclue"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                            user=owner.st_uid, group=owner.st_gid, extra_groups=[], env={}, cwd="/")
            os.set_blocking(self.geoclue.stdout.fileno(), False)
        for line in (self.geoclue.stdout.read() or b"").splitlines():
            lat, lon, acc, when = map(float, json.loads(line))
            if (r := network_radius(acc, time.time() - when)) and abs(lat) <= 90 and abs(lon) <= 180:
                self.place(l, lat, lon, r)
                return f"±{r / 1000:.1f} km"
        return f"no good answer in {NET_WAIT} s" if boot() - self.t0 > NET_WAIT or self.geoclue.poll() is not None else None

    def help(self, l):
        if self.ttff is not None or clock_error() is None:      # every hint needs the right time
            return
        for name, give in list(self.todo.items()):
            try:
                if (what := give(l)) is None:
                    continue
                self.given[name] = what
                del self.todo[name]
                log(f"given {name}: {self.given[name]}, {boot() - self.t0:.1f} s after GPS on")
            except ERRORS as e:    # LOC 4: engine busy, again in 2 s
                why = str(e) if isinstance(e, RuntimeError) else type(e).__name__
                if self.failed.get(name) != why:
                    log(f"{name} not given: {why}")
                self.failed[name] = why

    def look(self, t):
        now = time.time()
        if not NOPOS.exists() and any(same(p[3:], self.hints) and p[1] < 4 for p in positions(t, now)):
            NOPOS.touch()
            log("the modem showed our position hint as a fix: position hints are off from now on")
        if clock_error() is None or not (p := real_fix(t, now, self.hints)):
            return
        if self.ttff is None:
            self.ttff = boot() - self.t0
            log(f"FIRST FIX after {self.ttff:.0f} s, {p[1]} satellites, HDOP {p[2]}, given: {self.given or 'nothing'}")
        if boot() - self.saved > 60:
            self.saved = boot()
            tmp = FIX.with_suffix(".tmp")
            tmp.write_text(json.dumps({"time": now, "lat": p[3], "lon": p[4]}))
            tmp.replace(FIX)

    def end(self):
        if self.geoclue:
            self.geoclue.kill()
            self.geoclue.wait()
        log(f"GPS off after {boot() - self.t0:.0f} s" + ("" if self.ttff is not None else f", no fix, given: {self.given or 'nothing'}"))


boot = lambda: time.clock_gettime(time.CLOCK_BOOTTIME)


def refresh():
    """Keep orbits in the modem and on disk for at least the next 24 hours."""
    with socket.socket(42, 2) as s:
        l = Loc(s)
        if not XTRA.exists() or validity(l) - time.time() < DAY:
            log("XTRA downloaded" if download(l) else "XTRA not downloaded, next try in 4 h")
            try:
                give_xtra(l)
                log(f"XTRA in the modem is valid for {(validity(l) - time.time()) / 3600:.0f} h")
            except ERRORS as e:             # the next GPS start gives it
                log(f"XTRA not given: {type(e).__name__}")


def main():
    os.umask(0o077)
    # tells at once when GPS is turned on or off; the timeouts below do not wake a sleeping phone
    bus = subprocess.Popen(["gdbus", "monitor", "--system", "--dest", "org.freedesktop.ModemManager1"], stdout=subprocess.PIPE)
    session, masked, checked, mode = None, 0, -RETRY, ""
    while True:
        try:
            if "gps-" in "".join(re.findall(r"modem\.location\.enabled\.value.*", mm("-K", "--location-status"))):
                session = session or Session()
                with socket.socket(42, 2) as s:
                    l = Loc(s)
                    session.help(l)
                    t = mm("--location-get")
                    session.look(t)
                    if (m := summary(t)[:5]) != mode:   # a fix may last 2 s: every change goes to the journal, no coordinates
                        mode = m
                        q = [g.split(",")[5:8] for g in re.findall(r"\$..GGA,([^*\r\n]*)", t)]
                        log(f"now {summary(t)}, GGA quality/used/HDOP {q}")
                    if boot() - masked >= 10:       # ModemManager sets its own mask each time GPS is turned on
                        masked = boot()
                        l.call(0x3e, tlv(1, "I", 0x3ffff))
                        log(summary(t))
            elif session:
                session.end()
                session = None
            elif boot() - checked > RETRY and clock_error() is not None and not OFF.exists():
                refresh()
                checked = boot()
        except ERRORS as e:                 # the modem is starting, restarting or busy
            log(f"LOC: {type(e).__name__}")
        end = boot() + (60 if not session else 2)
        while (left := end - boot()) > 0 and select.select([bus.stdout], [], [], left)[0]:
            data = os.read(bus.stdout.fileno(), 65536)
            if not data:
                sys.exit("gdbus monitor ended")
            if b"Modem.Location" in data:
                break


if __name__ == "__main__":
    ask_geoclue() if sys.argv[1:] == ["geoclue"] else main()
