#!/usr/bin/python3
"""Double-tap-to-wake for OnePlus 6T (rmi4 touch stays powered while the panel is off).

Watches the touchscreen evdev node; when the display is off and two short taps land
close together, emits KEY_WAKEUP from a uinput device. phoc treats every key of a
keyboard as a wakeup key (gmobile GM_WAKEUP_KEY_DEFAULT=1) and unblanks; phoc itself
drops touches while the output is disabled, so taps never reach apps.
A tap with the proximity sensor covered (pocket) is ignored; no answer counts as not covered.

Shapes drawn on the dark screen do what DT2W_GESTURES says, as in OxygenOS. They work while the phone
is awake; in suspend only the double tap does (../kernel/0063). Shapes: V, < and > (one stroke),
O (either way round), II (two fingers down). Actions: torch, play, next, prev, wake.

Usage: dt2w.py            run (root: needs the evdev node and /dev/uinput)
       dt2w.py --selftest check the tap detector
Knobs via env: DT2W_TAP_MS, DT2W_GAP_MS, DT2W_SLOP_PX, DT2W_DIST_PX, DT2W_DEV, DT2W_DPMS, DT2W_PROX_MS,
DT2W_GESTURES ("" = none).
"""
import fcntl, glob, math, os, struct, sys, threading, time

TAP_MS = int(os.environ.get("DT2W_TAP_MS", 250))    # max finger-down time of one tap
GAP_MS = int(os.environ.get("DT2W_GAP_MS", 300))    # max pause between the two taps
SLOP_PX = int(os.environ.get("DT2W_SLOP_PX", 40))   # max movement within one tap
DIST_PX = int(os.environ.get("DT2W_DIST_PX", 120))  # max distance between the two taps
PROX_MS = int(os.environ.get("DT2W_PROX_MS", 300))  # wait for the proximity sensor, 0 = do not ask
DEV_NAME = os.environ.get("DT2W_DEV", "Synaptics S3706B")
DPMS = os.environ.get("DT2W_DPMS", "/sys/class/drm/card0-DSI-1/dpms")

GESTURES = dict(g.split("=") for g in os.environ.get(
    "DT2W_GESTURES", "V=torch II=play <=prev >=next").split())
TORCH = "/sys/class/leds/white:flash/"
TORCH_LEVEL = 0.4       # of the maximum: the LED stays on until told otherwise

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
BTN_TOUCH, KEY_WAKEUP = 0x14a, 143
ABS_MT_SLOT, ABS_MT_X, ABS_MT_Y, ABS_MT_TRACKING_ID = 0x2f, 0x35, 0x36, 0x39
EV = struct.Struct("llHHi")  # struct input_event, 64-bit
MEDIA_KEYS = {"play": 164, "next": 163, "prev": 165}

GESTURE_S = 2           # longest drawing
GESTURE_PX = 250        # smallest one
GESTURE_FIT = 0.11      # mean distance to the ideal shape, as a part of its size; a U is 0.13 from a V
CIRCLE = [(math.sin(i * math.pi / 8), -math.cos(i * math.pi / 8)) for i in range(17)]
SHAPES = {"V": [(0, 0), (1, 2), (2, 0)], "<": [(1, 0), (0, 1), (1, 2)], ">": [(0, 0), (1, 1), (0, 2)], "O": CIRCLE}


class Detector:
    """Feed evdev events (t in seconds); feed() returns True on a double tap."""

    def __init__(self):
        self.x = self.y = 0   # last seen coordinates (MT slot 0 / any finger)
        self.down = None      # (t, x, y) of the current touch, x=None until first frame
        self.fingers = 0
        self.multi = False
        self.last = None      # (down time, x, y) of the previous valid tap

    def feed(self, t, type_, code, value):
        if type_ == EV_ABS:
            if code == ABS_MT_X:
                self.x = value
            elif code == ABS_MT_Y:
                self.y = value
            elif code == ABS_MT_TRACKING_ID:
                self.fingers = max(0, self.fingers + (1 if value >= 0 else -1))
                self.multi |= self.fingers > 1
        elif type_ == EV_KEY and code == BTN_TOUCH:
            if value:
                self.down, self.multi = (t, None, None), False
            else:
                return self._lift(t)
        elif type_ == EV_SYN and self.down and self.down[1] is None:
            self.down = (self.down[0], self.x, self.y)  # first frame of the touch
        return False

    def _lift(self, t):
        d, self.down = self.down, None
        if (not d or d[1] is None or self.multi or (t - d[0]) * 1000 > TAP_MS
                or abs(self.x - d[1]) > SLOP_PX or abs(self.y - d[2]) > SLOP_PX):
            self.last = None
            return False
        prev, self.last = self.last, d
        if (prev and (d[0] - prev[0]) * 1000 <= TAP_MS + GAP_MS
                and abs(d[1] - prev[1]) <= DIST_PX and abs(d[2] - prev[2]) <= DIST_PX):
            self.last = None
            return True
        return False


def resample(pts, n=32):
    """n points at equal distances along the line, centred and scaled to a size of 1."""
    at = [0]
    for a, b in zip(pts, pts[1:]):
        at.append(at[-1] + math.dist(a, b))
    out, j = [], 1
    for i in range(n):
        d = at[-1] * i / (n - 1)
        while j < len(pts) - 1 and at[j] < d:
            j += 1
        k = min(1, (d - at[j - 1]) / ((at[j] - at[j - 1]) or 1))
        out.append([a + (b - a) * k for a, b in zip(pts[j - 1], pts[j])])
    lo, hi = [min(c) for c in zip(*out)], [max(c) for c in zip(*out)]
    # both sides to 1: people draw a V narrow or wide. A nearly straight line fits nothing then
    w, h = (max(b - a, 1e-9) for a, b in zip(lo, hi))
    return [((x - lo[0]) / w, (y - lo[1]) / h) for x, y in out]


def recognise(paths):
    """Name of the shape drawn by one or two fingers, or None. paths: lists of (x, y), y down."""
    paths = [p for p in paths if len(p) > 1]
    if len(paths) == 2:
        straight = all(p[-1][1] - p[0][1] > GESTURE_PX and abs(p[-1][0] - p[0][0]) < (p[-1][1] - p[0][1]) / 3
                       for p in paths)
        return "II" if straight else None
    if len(paths) != 1:
        return None
    size = [max(c) - min(c) for c in zip(*paths[0])]
    if max(size) < GESTURE_PX or min(size) < max(size) / 5:
        return None
    pts, best = resample(paths[0]), (GESTURE_FIT, None)
    for name, shape in SHAPES.items():
        ways = [shape]
        if name == "O":     # from any point and either way round
            ring = shape[:-1]
            ways = [r[i:] + r[:i + 1] for r in (ring, ring[::-1]) for i in range(16)]
        for way in ways:
            fit = sum(map(math.dist, pts, resample(way))) / len(pts)
            best = min(best, (fit, name), key=lambda b: b[0])
    return best[1]


class Strokes:
    """What each finger draws from the first touch until all are lifted; feed() returns the paths then."""

    def __init__(self, wanted=lambda: True):
        self.wanted = wanted    # asked once per drawing, so that a lit screen costs nothing
        self.slot, self.pos, self.paths, self.drawing, self.start = 0, {}, {}, None, 0

    def feed(self, t, type_, code, value):
        if type_ == EV_ABS:
            if code == ABS_MT_SLOT:
                self.slot = value
            elif code == ABS_MT_TRACKING_ID:
                if value < 0:
                    self.pos.pop(self.slot, None)
                else:
                    self.pos[self.slot] = [None, None]
            elif code in (ABS_MT_X, ABS_MT_Y) and self.slot in self.pos:
                self.pos[self.slot][code == ABS_MT_Y] = value
        elif type_ == EV_KEY and code == BTN_TOUCH and value:
            self.drawing, self.start, self.paths = self.wanted(), t, {}
        elif type_ == EV_KEY and code == BTN_TOUCH:
            done, self.drawing = self.drawing, None
            if done and t - self.start <= GESTURE_S:
                return list(self.paths.values())
        elif type_ == EV_SYN and self.drawing and len(self.paths) < 4:
            for slot, p in self.pos.items():
                if None not in p and (path := self.paths.setdefault(slot, []))[-1:] != [tuple(p)]:
                    path.append(tuple(p))
        return None


def find_dev():
    for n in glob.glob("/sys/class/input/event*/device/name"):
        if open(n).read().strip() == DEV_NAME:
            return "/dev/input/" + n.split("/")[4]
    sys.exit(f"dt2w: no input device named {DEV_NAME!r}")


def make_uinput(name=b"dt2w", keys=(KEY_WAKEUP,)):
    fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    fcntl.ioctl(fd, 0x40045564, EV_KEY)       # UI_SET_EVBIT
    for key in keys:
        fcntl.ioctl(fd, 0x40045565, key)      # UI_SET_KEYBIT
    setup = struct.pack("HHHH80sI", 0x06, 0x0001, 0x0001, 1, name, 0)  # BUS_VIRTUAL
    fcntl.ioctl(fd, 0x405c5503, setup)        # UI_DEV_SETUP
    fcntl.ioctl(fd, 0x5501)                   # UI_DEV_CREATE
    return fd


def screen_off():
    try:
        return open(DPMS).read().strip() == "Off"
    except OSError:
        return False


def ask_proximity(out):
    sys.path.insert(0, "/usr/local/lib/motiond")
    import see
    s = see.See()   # closed with the socket, which also turns the sensor off
    uid = s.lookup(["proximity"])["proximity"][0]
    s.request(uid, 514)
    end = time.monotonic() + 1
    while not out and time.monotonic() < end:
        out += [dict(see.parse(p)).get(1) == 1 for u, mid, _, p in s.recv(1) or [] if (u, mid) == (uid, 769)]


def covered(ask=ask_proximity):
    """Whether something covers the proximity sensor; False if it does not say so in PROX_MS."""
    out = []
    if PROX_MS:
        t = threading.Thread(target=ask, args=(out,), daemon=True)
        t.start()
        t.join(PROX_MS / 1000)
    return bool(out and out[-1])


def wake(fd, key=KEY_WAKEUP):
    for c, v in ((key, 1), (0, 0), (key, 0), (0, 0)):
        os.write(fd, EV.pack(0, 0, EV_KEY if c else EV_SYN, c, v))


def torch(led=TORCH):
    with open(led + "brightness") as f:
        lit = int(f.read())
    with open(led + "max_brightness") as f:
        level = 0 if lit else round(int(f.read()) * TORCH_LEVEL)
    with open(led + "brightness", "w") as f:
        f.write(str(level))


def act(action, ufd, media):
    if action == "wake":
        wake(ufd)
    elif action == "torch":
        torch()
    elif action in MEDIA_KEYS:
        wake(media, MEDIA_KEYS[action])
    else:
        print(f"dt2w: no such action: {action!r}", flush=True)


def main():
    ufd = make_uinput()
    # a device of its own: 70-dt2w.rules keeps these keys from lighting the screen
    media = make_uinput(b"dt2w media", MEDIA_KEYS.values())
    path = find_dev()
    det = Detector()
    strokes = Strokes(screen_off)
    with open(path, "rb", buffering=0) as f:
        print(f"dt2w: watching {path}", flush=True)
        while True:
            data = f.read(EV.size * 64)
            for i in range(0, len(data), EV.size):
                sec, usec, type_, code, value = EV.unpack_from(data, i)
                if det.feed(sec + usec / 1e6, type_, code, value) and screen_off():
                    if covered():
                        print("dt2w: double tap, but proximity is covered", flush=True)
                    else:
                        print("dt2w: double tap -> KEY_WAKEUP", flush=True)
                        wake(ufd)
                drawn = GESTURES and strokes.feed(sec + usec / 1e6, type_, code, value)
                shape = recognise(drawn) if drawn else None
                if shape in GESTURES and screen_off() and not covered():
                    print(f"dt2w: {shape} -> {GESTURES[shape]}", flush=True)
                    try:
                        act(GESTURES[shape], ufd, media)
                    except OSError as e:
                        print("dt2w:", e, flush=True)


def selftest():
    def tap(d, t, x, y, dur=0.08, move=0):
        evs = [(EV_ABS, ABS_MT_SLOT, 0), (EV_ABS, ABS_MT_TRACKING_ID, 1),
               (EV_ABS, ABS_MT_X, x), (EV_ABS, ABS_MT_Y, y), (EV_KEY, BTN_TOUCH, 1), (EV_SYN, 0, 0)]
        hits = [d.feed(t, *e) for e in evs]
        hits += [d.feed(t + dur / 2, EV_ABS, ABS_MT_X, x + move), d.feed(t + dur / 2, EV_SYN, 0, 0)]
        for e in ((EV_ABS, ABS_MT_TRACKING_ID, -1), (EV_KEY, BTN_TOUCH, 0), (EV_SYN, 0, 0)):
            hits.append(d.feed(t + dur, *e))
        return any(hits)

    d = Detector()
    assert not tap(d, 0.0, 500, 1000)
    assert tap(d, 0.25, 520, 1010), "double tap"
    assert not tap(d, 0.5, 520, 1010), "third tap starts a new pair"
    d = Detector()
    tap(d, 0.0, 500, 1000); assert not tap(d, 1.0, 500, 1000), "too slow"
    d = Detector()
    tap(d, 0.0, 500, 1000); assert not tap(d, 0.25, 800, 1000), "too far"
    d = Detector()
    tap(d, 0.0, 500, 1000, move=200); assert not tap(d, 0.25, 500, 1000), "swipe is no tap"
    d = Detector()
    tap(d, 0.0, 500, 1000, dur=0.6); assert not tap(d, 0.8, 500, 1000), "long press is no tap"
    assert covered(lambda out: out.append(True)), "pocket"
    assert not covered(lambda out: out.append(False)), "open"
    t = time.monotonic()
    assert not covered(lambda out: time.sleep(5)) and time.monotonic() - t < 1, "silent sensor"
    threading.excepthook = lambda a: None
    assert not covered(lambda out: 1 / 0), "broken sensor"

    import random
    rnd = random.Random(1)

    def hand(shape, w=500, h=700, bow=0, jitter=8):
        """The shape as drawn by hand: stretched, bent, trembling, with uneven speed."""
        pts = []
        for a, b in zip(shape, shape[1:]):
            n = rnd.randint(1, 4) if len(shape) > 10 else rnd.randint(4, 15)
            pts += [(a[0] + (b[0] - a[0]) * i / n + bow * math.sin(math.pi * i / n),
                     a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
        pts.append(shape[-1])
        return [(300 + x * w + rnd.gauss(0, jitter), 900 + y * h + rnd.gauss(0, jitter)) for x, y in pts]

    for _ in range(100):
        w, h, bow = rnd.uniform(150, 350), rnd.uniform(200, 400), rnd.uniform(-0.1, 0.1)
        for name in "V<>":
            assert recognise([hand(SHAPES[name], w, h, bow)]) == name, name
        i, ring = rnd.randrange(16), CIRCLE[:-1][::rnd.choice((1, -1))]
        assert recognise([hand(ring[i:] + ring[:i + 1], w, h)]) == "O"
        for name, other in (("line", [(0, 0), (1, 2)]), ("L", [(0, 0), (0, 2), (1, 2)]), ("A", [(0, 2), (1, 0), (2, 2)]),
                            ("S", [(1, 0), (0, 0), (0, 1), (1, 1), (1, 2), (0, 2)]),
                            ("Z", [(0, 0), (1, 0), (0, 2), (1, 2)]), ("down", [(0, 0), (0.05, 3)])):
            assert recognise([hand(other, w, h)]) is None, name
    down = [(400, 700), (405, 900), (398, 1200)]
    assert recognise([down, [(x + 200, y) for x, y in down]]) == "II"
    assert recognise([down, down[::-1]]) is None and recognise([down] * 3) is None and recognise([]) is None

    st, out = Strokes(), []
    for t, *e in ((0, EV_ABS, ABS_MT_SLOT, 0), (0, EV_ABS, ABS_MT_TRACKING_ID, 1), (0, EV_ABS, ABS_MT_X, 5),
                  (0, EV_ABS, ABS_MT_Y, 6), (0, EV_KEY, BTN_TOUCH, 1), (0, EV_SYN, 0, 0), (.1, EV_ABS, ABS_MT_SLOT, 1),
                  (.1, EV_ABS, ABS_MT_TRACKING_ID, 2), (.1, EV_ABS, ABS_MT_X, 50), (.1, EV_ABS, ABS_MT_Y, 60),
                  (.1, EV_SYN, 0, 0), (.2, EV_ABS, ABS_MT_Y, 70), (.2, EV_SYN, 0, 0),
                  (.3, EV_ABS, ABS_MT_TRACKING_ID, -1), (.3, EV_ABS, ABS_MT_SLOT, 0),
                  (.3, EV_ABS, ABS_MT_TRACKING_ID, -1), (.3, EV_KEY, BTN_TOUCH, 0), (.3, EV_SYN, 0, 0)):
        out.append(st.feed(t, *e))
    assert [o for o in out if o] == [[[(5, 6)], [(50, 60), (50, 70)]]], out

    import tempfile
    with tempfile.TemporaryDirectory() as led:
        for f, v in (("/brightness", "0"), ("/max_brightness", "255")):
            open(led + f, "w").write(v)
        torch(led + "/"); assert open(led + "/brightness").read() == "102"
        torch(led + "/"); assert open(led + "/brightness").read() == "0"
    print("selftest ok")


if __name__ == "__main__":
    selftest() if "--selftest" in sys.argv else main()
