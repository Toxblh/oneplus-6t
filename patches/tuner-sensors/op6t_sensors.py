"""Tuner page with every OnePlus 6T sensor that answers. SSC sensors come straight from the SLPI through
motiond's see.py: an own QRTR socket, so motiond and iio-sensor-proxy are not disturbed and closing it
drops every request. The rest is sysfs, evdev and logind. Works only while the page is visible, no root.

python3 op6t_sensors.py --selftest   check the decoding without hardware
"""
import fcntl, glob, math, struct, sys, threading, time

sys.path.append("/usr/local/lib/motiond")
import see

# SEE data type -> rate, Hz (None: the sensor reports changes by itself)
SSC = {"accel": 13, "gyro": 13, "gravity": 10, "rotv": 10, "fmv": 10, "sensor_temperature": 1,
       "rmd": None, "sig_motion": None, "tilt": None, "pickup": None, "pocket": None, "device_orient": None,
       "bring_to_ear": None, "multishake": None, "ambient_light": None, "rgb": None, "proximity": None}
SERVICE_MSGS = (128, 129, 130, 768, 1022)   # attributes, errors, configuration, factory calibration
QUIET_S = 3
STEPS = "/var/lib/motiond/steps.csv"
SLIDER = {0: "вверху: без звука", 1: "посередине: вибрация", 2: "внизу: звонок"}
ORIENT = {0: "прямо", 1: "на боку, правый край вверху", 2: "вверх ногами", 3: "на боку, левый край вверху"}
WINDS = ("север", "северо-восток", "восток", "юго-восток", "юг", "юго-запад", "запад", "северо-запад")
EVIOCGABS_SLIDER = (2 << 30) | (24 << 16) | (ord("E") << 8) | (0x40 + 0x22)   # ABS_SND_PROFILE


def decode(mid, payload):
    """SEE event -> value, None if the message is not a measurement"""
    if mid in SERVICE_MSGS:
        return None
    pb = see.parse(payload)
    if mid in (1025, 1027, 1028):
        return see.floats(pb) or None
    return dict(pb).get(1, True)


def angles(q):
    """rotation vector -> heading, pitch, roll in degrees, as Android getOrientation()"""
    x, y, z, w = q[:4]
    return (math.degrees(math.atan2(2 * (x * y - z * w), 1 - 2 * (x * x + z * z))) % 360,
            math.degrees(math.asin(max(-1, min(1, -2 * (y * z + x * w))))),
            math.degrees(math.atan2(-2 * (x * z - y * w), 1 - 2 * (x * x + y * y))))


def xyz(v, unit, k=1, digits=1):
    return "   ".join(f"{a} {b * k:+.{digits}f}" for a, b in zip("xyz", v)).replace("-", "−") + f" {unit}"


def norm(v):
    return math.sqrt(sum(c * c for c in v[:3]))


def compass(q, get):
    a = angles(q)[0]
    field = get("fmv")
    text = f"{a:.0f}° {WINDS[round(a / 45) % 8]}"
    if field and not 25 <= norm(field) <= 65:   # the Earth's field
        text += "\nНе откалиброван, курсу не верить: 20 секунд покрутите телефон «восьмёркой» вдали от магнитов"
    return text


def rotation(q, get):
    a = angles(q)
    return f"курс {a[0]:.0f}°   наклон {a[1]:.0f}°   крен {a[2]:.0f}°".replace("-", "−")


def facing(g, get):
    return "вверх" if g[2] > 7 else "вниз" if g[2] < -7 else "вбок"


def colour(v, get):
    kelvin, r, g, b = v[:4]
    if r + g + b <= 0:
        return "темно, цвет не определить"
    word = "тёплый" if kelvin < 3500 else "нейтральный" if kelvin < 5500 else "холодный"
    return f"≈{round(kelvin, -2):.0f} K, {word}\nкрасный {r:.0f}   зелёный {g:.0f}   синий {b:.0f}"


# group, [(key, title, kind, value -> text)]; kind: stream (must keep coming), state (last value holds), event (time only)
PAGE = [
    ("Движение", [
        ("steps", "Шаги за сегодня", "state", lambda v, _: str(v)),
        ("accel", "Акселерометр", "stream", lambda v, _: xyz(v, "м/с²")),
        ("gyro", "Гироскоп", "stream", lambda v, _: xyz(v, "°/с", 180 / math.pi)),
        ("rmd", "Покой или движение", "state", lambda v, _: {1: "покой", 2: "движение"}.get(v, "ещё не определил")),
        ("pickup", "Подъём", "state", lambda v, _: "поднят" if v[0] > 0 else "не поднят"),
        ("sig_motion", "Заметное перемещение", "event", None),
        ("tilt", "Наклон", "event", None),
        ("multishake", "Встряхивание", "event", None),
    ]),
    ("Положение", [
        ("compass", "Компас", "stream", compass),
        ("fmv", "Магнитное поле", "stream", lambda v, _: f"{norm(v):.0f} мкТл\n{xyz(v, 'мкТл', digits=0)}"),
        ("rotv", "Вектор поворота", "stream", rotation),
        ("gravity", "Гравитация", "stream", lambda v, _: xyz(v, "м/с²")),
        ("device_orient", "Ориентация", "state", lambda v, _: ORIENT.get(v, f"код {v}")),
        ("facing", "Экран смотрит", "stream", facing),
        ("bring_to_ear", "Поднесение к уху", "event", None),
    ]),
    ("Окружение", [
        ("ambient_light", "Свет", "state", lambda v, _: f"{v[0]:.0f} лк"),
        ("rgb", "Цвет света", "state", colour),
        ("proximity", "Приближение", "state", lambda v, _: "закрыт" if v == 1 else "открыт"),
        ("pocket", "В кармане", "state", lambda v, _: "да" if v[0] > 0 else "нет"),
        ("hall", "Датчик магнита (Холла)", "state", lambda v, _: "магнит рядом, чехол закрыт" if v else "магнита нет"),
        ("slider", "Слайдер", "state", lambda v, _: SLIDER.get(v, f"код {v}")),
    ]),
    ("Температура", [
        (key, title, "state", lambda v, _: f"{v:.1f} °C") for key, title in (
            ("battery", "Батарея"), ("cpu", "Процессор, самое горячее ядро"), ("gpu", "Графика"))
    ] + [("sensor_temperature", "Датчик движения", "stream", lambda v, _: f"{v[0]:.1f} °C")]),
]
ALIAS = {"compass": "rotv", "facing": "gravity"}   # rows computed from another sensor
MISSING = "Барометра, термометра воздуха и датчика влажности в этом телефоне нет."


def today(text):
    for line in text.splitlines():
        day, _, n = line.partition(",")
        if day == time.strftime("%F") and n.isdigit():
            return int(n)
    return 0


def read(path):
    with open(path) as f:
        return f.read().strip()


class Reader(threading.Thread):
    """Fills self.data: key -> (monotonic, wall clock, value)."""

    def __init__(self):
        super().__init__(daemon=True)
        self.data, self.absent, self.stop, self.error = {}, set(), threading.Event(), None
        self.began = time.monotonic()
        self.slider = self.bus = None

    def put(self, key, value):
        if value is not None:
            self.data[key] = (time.monotonic(), time.strftime("%T"), value)

    def run(self):
        ssc, kinds, poll_at, retry_at = None, {}, 0, 0
        while not self.stop.is_set():
            now = time.monotonic()
            if now >= poll_at:
                self.poll()
                poll_at = now + 1
            try:
                if ssc is None and now >= retry_at:
                    ssc = see.See()
                    kinds = self.subscribe(ssc)
                    self.error = None
                if ssc is None:
                    self.stop.wait(0.3)
                    continue
                self.take(ssc, kinds, ssc.recv(0.3))
            except OSError as e:
                self.error = str(e)
                if ssc:
                    ssc.s.close()
                ssc, retry_at = None, now + 3
        if ssc:
            ssc.s.close()

    def subscribe(self, ssc):
        found = ssc.lookup(SSC)
        if not found:
            raise OSError("SLPI does not answer")
        self.absent = {t for t in SSC if not found.get(t)}
        kinds = {found[t][0]: t for t in SSC if t not in self.absent}
        for uid, t in kinds.items():
            hz = SSC[t]
            ssc.request(uid, *((513, b"\x0d" + struct.pack("<f", hz)) if hz else (514, b"")))
            end = time.monotonic() + 0.3   # wait for the reply: the SLPI drops part of a burst
            while time.monotonic() < end and not self.stop.is_set():
                got = ssc.recv(0.1)
                if got == []:
                    break
                self.take(ssc, kinds, got)
        self.began = time.monotonic()
        return kinds

    def take(self, ssc, kinds, events):
        for uid, mid, _, payload in events or []:
            if uid in kinds:
                self.event(ssc, kinds[uid], uid, mid, payload)

    def event(self, ssc, kind, uid, mid, payload):
        try:
            value = decode(mid, payload)
        except (ValueError, LookupError, struct.error):   # an odd packet is no reason to drop the link
            return
        self.put(kind, value)
        if kind == "sig_motion" and value is not None:   # fires once per request
            ssc.request(uid, 514)

    def poll(self):
        for key, fn in (("steps", lambda: today(read(STEPS))), ("battery", self.battery), ("cpu", lambda: self.zone("cpu")),
                        ("gpu", lambda: self.zone("gpu")), ("slider", self.read_slider), ("hall", self.lid)):
            try:
                value = fn()
            except (OSError, ValueError):
                value = None
            if value is None:
                self.data.pop(key, None)
            self.put(key, value)

    @staticmethod
    def battery():
        path = glob.glob("/sys/class/power_supply/bq27*/temp")
        return int(read(path[0])) / 10 if path else None

    @staticmethod
    def zone(prefix):
        best = None
        for z in glob.glob("/sys/class/thermal/thermal_zone*"):
            try:
                if read(z + "/type").startswith(prefix):
                    best = max(best or -273, int(read(z + "/temp")) / 1000)
            except OSError:   # a zone may be asleep
                pass
        return best

    def read_slider(self):
        if self.slider is None:
            for name in glob.glob("/sys/class/input/event*/device/name"):
                if read(name) == "Alert slider":
                    self.slider = open("/dev/input/" + name.split("/")[4], "rb", buffering=0)
        if self.slider is None:
            return None
        buf = bytearray(24)
        fcntl.ioctl(self.slider, EVIOCGABS_SLIDER, buf)
        return struct.unpack_from("i", buf)[0]

    def lid(self):
        """logind watches the switch (the input device itself needs root)"""
        if not any(read(n) == "Hall effect sensor" for n in glob.glob("/sys/class/input/event*/device/name")):
            return None
        from gi.repository import Gio, GLib
        try:
            self.bus = self.bus or Gio.bus_get_sync(Gio.BusType.SYSTEM)
            return self.bus.call_sync("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.DBus.Properties",
                                      "Get", GLib.Variant("(ss)", ("org.freedesktop.login1.Manager", "LidClosed")),
                                      None, Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
        except GLib.Error:
            return None

    def get(self, key, fresh=False):
        t, _, value = self.data.get(key, (0, "", None))
        return value if not fresh or time.monotonic() - t < QUIET_S else None

    def text(self, key, kind, fmt):
        source = ALIAS.get(key, key)
        if source in self.absent:
            return "прошивка датчиков его не объявляет"
        if source in SSC and self.error:
            return "нет связи с процессором датчиков"
        if kind == "event":
            return f"сработал в {self.data[source][1]}" if source in self.data else "пока не срабатывал"
        value = self.get(source, fresh=kind == "stream")
        if value is None:
            return "…" if time.monotonic() - self.began < QUIET_S else "молчит"
        return fmt(value, self.get)


def build_page(Adw, GLib, Gtk):
    page = Adw.PreferencesPage()
    rows, state = [], {"reader": None, "timer": 0, "root": None, "suspended": 0}
    for title, items in PAGE:
        group = Adw.PreferencesGroup(title=title)
        for key, name, kind, fmt in items:
            row = Adw.ActionRow(title=name, subtitle="…", subtitle_lines=0, use_markup=False,
                                css_classes=["property", "numeric"])
            group.add(row)
            rows.append((row, key, kind, fmt))
        page.add(group)
    page.add(Adw.PreferencesGroup(description=MISSING))

    def tick():
        for row, *what in rows:
            text = state["reader"].text(*what)
            if row.get_subtitle() != text:
                row.set_subtitle(text)
        return True

    def update(*_):
        on = page.get_mapped() and not state["root"].props.suspended
        if on and not state["reader"]:
            state["reader"] = Reader()
            state["reader"].start()
            state["timer"] = GLib.timeout_add(200, tick)
        elif not on and state["reader"]:
            GLib.source_remove(state["timer"])
            state["reader"].stop.set()
            state["reader"] = None

    def mapped(_):
        state["root"] = page.get_root()
        state["suspended"] = state["root"].connect("notify::suspended", update)
        update()

    def unmapped(_):
        state["root"].disconnect(state["suspended"])
        update()
    page.connect("map", mapped)
    page.connect_after("unmap", unmapped)
    page.reader = lambda: state["reader"]   # for the test
    return page


def selftest():
    f = lambda *v: b"".join(b"\x0d" + struct.pack("<f", x) for x in v)
    assert decode(768, b"") is None and decode(774, b"") is True and decode(776, b"\x08\x01") == 1
    assert decode(769, b"\x08\x00\x10\x05") == 0 and decode(1027, f(1, 63)) == (1, 63)
    q = (-0.667, -0.0781, -0.7302, 0.1251)      # taken on the phone, libssc said 163.32
    assert abs(angles(q)[0] - 163.3) < 0.1
    r = Reader()
    text = {k: (kind, fmt) for _, items in PAGE for k, _, kind, fmt in items}
    say = lambda k: r.text(k, *text[k])
    assert say("accel") == "…" and say("tilt") == "пока не срабатывал"
    r.began -= 10
    assert say("accel") == "молчит" and say("facing") == "молчит", "silence is not zero"
    r.put("rotv", q); r.put("fmv", (101.4, -606, 192.7)); r.put("gravity", (0, 0, -9.8))
    assert say("compass").startswith("163° юг\nНе откалиброван") and say("facing") == "вниз"
    r.put("fmv", (30, 20, -30)); assert say("compass") == "163° юг"
    r.data["gravity"] = (time.monotonic() - 9, "", (0, 0, 9.8)); assert say("gravity") == "молчит"
    r.put("rgb", (2607, 120, 58, 35)); assert say("rgb").startswith("≈2600 K, тёплый")
    r.absent = {"tilt"}; assert "не объявляет" in say("tilt")
    r.error = "x"; assert say("accel").startswith("нет связи")
    assert today(time.strftime("%F") + ",42\n") == 42 and today("2000-01-01,5") == 0
    print("selftest ok")


if __name__ == "__main__":
    selftest()
else:
    import gi
    gi.require_version("Adw", "1")
    gi.require_version("Gtk", "4.0")
    gi.require_version("Tuner", "1")
    from gi.repository import Adw, GLib, Gtk, Tuner

    class Op6tSensors(Tuner.Addin):
        def do_activate(self):
            self.page = Tuner.Page(id="op6t-sensors-page", title="Датчики телефона", icon_name="preferences-system-details-symbolic",
                                   content=build_page(Adw, GLib, Gtk))
            self.add_page(self.page)
