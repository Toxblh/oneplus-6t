#!/usr/bin/python3
"""Double-tap-to-wake for OnePlus 6T (rmi4 touch stays powered while the panel is off).

Watches the touchscreen evdev node; when the display is off and two short taps land
close together, emits KEY_WAKEUP from a uinput device. phoc treats every key of a
keyboard as a wakeup key (gmobile GM_WAKEUP_KEY_DEFAULT=1) and unblanks; phoc itself
drops touches while the output is disabled, so taps never reach apps.

Usage: dt2w.py            run (root: needs the evdev node and /dev/uinput)
       dt2w.py --selftest check the tap detector
Knobs via env: DT2W_TAP_MS, DT2W_GAP_MS, DT2W_SLOP_PX, DT2W_DIST_PX, DT2W_DEV, DT2W_DPMS.
"""
import fcntl, glob, os, struct, sys, time

TAP_MS = int(os.environ.get("DT2W_TAP_MS", 250))    # max finger-down time of one tap
GAP_MS = int(os.environ.get("DT2W_GAP_MS", 300))    # max pause between the two taps
SLOP_PX = int(os.environ.get("DT2W_SLOP_PX", 40))   # max movement within one tap
DIST_PX = int(os.environ.get("DT2W_DIST_PX", 120))  # max distance between the two taps
DEV_NAME = os.environ.get("DT2W_DEV", "Synaptics S3706B")
DPMS = os.environ.get("DT2W_DPMS", "/sys/class/drm/card0-DSI-1/dpms")

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
BTN_TOUCH, KEY_WAKEUP = 0x14a, 143
ABS_MT_SLOT, ABS_MT_X, ABS_MT_Y, ABS_MT_TRACKING_ID = 0x2f, 0x35, 0x36, 0x39
EV = struct.Struct("llHHi")  # struct input_event, 64-bit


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


def find_dev():
    for n in glob.glob("/sys/class/input/event*/device/name"):
        if open(n).read().strip() == DEV_NAME:
            return "/dev/input/" + n.split("/")[4]
    sys.exit(f"dt2w: no input device named {DEV_NAME!r}")


def make_uinput():
    fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    fcntl.ioctl(fd, 0x40045564, EV_KEY)       # UI_SET_EVBIT
    fcntl.ioctl(fd, 0x40045565, KEY_WAKEUP)   # UI_SET_KEYBIT
    setup = struct.pack("HHHH80sI", 0x06, 0x0001, 0x0001, 1, b"dt2w", 0)  # BUS_VIRTUAL
    fcntl.ioctl(fd, 0x405c5503, setup)        # UI_DEV_SETUP
    fcntl.ioctl(fd, 0x5501)                   # UI_DEV_CREATE
    return fd


def screen_off():
    try:
        return open(DPMS).read().strip() == "Off"
    except OSError:
        return False


def wake(fd):
    for c, v in ((KEY_WAKEUP, 1), (0, 0), (KEY_WAKEUP, 0), (0, 0)):
        os.write(fd, EV.pack(0, 0, EV_KEY if c else EV_SYN, c, v))


def main():
    ufd = make_uinput()
    path = find_dev()
    det = Detector()
    with open(path, "rb", buffering=0) as f:
        print(f"dt2w: watching {path}", flush=True)
        while True:
            data = f.read(EV.size * 64)
            for i in range(0, len(data), EV.size):
                sec, usec, type_, code, value = EV.unpack_from(data, i)
                if det.feed(sec + usec / 1e6, type_, code, value) and screen_off():
                    print("dt2w: double tap -> KEY_WAKEUP", flush=True)
                    wake(ufd)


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
    print("selftest ok")


if __name__ == "__main__":
    selftest() if "--selftest" in sys.argv else main()
