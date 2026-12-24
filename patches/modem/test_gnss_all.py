"""python3 test_gnss_all.py"""
import importlib.util, sys
from pathlib import Path
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent.parent / "tuner-gnss"))
spec = importlib.util.spec_from_file_location("g", here / "gnss-all.py")
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)

assert g.summary("$GPGSA,A,3,1*0\n$GLGSV,1,1,1,65,10,20,30*0\n$GPGSV,1,1,2,01,1,2,,02,3,4,25*0") == "fix 3 GL[65:30] GP[02:25]"

NOW = 10 * 86400 + 12 * 3600 + 5        # 12:00:05 UTC
def nmea(time="120000.00", q=1, n="07", hdop="1.2", mode=3, pos="0030.000000,N,00130.000000,W"):
    return f"$GNGSA,A,{mode},01,02*00\r\n$GPGGA,{time},{pos},{q},{n},{hdop},10.0,M,,M,,*00\r\n"
good = (1, 7, 1.2, .5, -1.5)
assert g.real_fix(nmea(), NOW) == good
assert g.real_fix(nmea(), NOW, [(.5001, -1.5)]) == good
for bad in (dict(q=0), dict(q=6), dict(n="03"), dict(n=""), dict(hdop="9.9"), dict(hdop=""), dict(mode=1), dict(pos=",,,"),
            dict(time="115900.00"), dict(time="")):
    assert g.real_fix(nmea(**bad), NOW) is None, bad
assert g.real_fix(nmea(), NOW, [(9, 9), (.5, -1.5)]) is None                     # our own hint handed back
assert g.real_fix(nmea(time="235959.00"), 86400 * 3 + 4) == good        # across midnight
assert g.radius(0) == 1000 and g.radius(3600) == 55000 and g.radius(86400) == 150000
assert g.radius(4 * 86400) is None and g.radius(-5) is None
assert g.network_radius(240, 0) == 3000 and g.network_radius(4000, 10) == 4150
assert all(g.network_radius(*x) is None for x in ((25000, 0), (240, 600), (0, 0), (float("nan"), 0)))
assert g.trusted("https://path1.xtracloud.net/xtra3grcej.bin")
for u in ("http://path1.xtracloud.net/x.bin", "https://evil.net/x.bin", "https://path1.xtracloud.net.evil.net/x.bin", "-ofile", "file:///etc/x.bin"):
    assert not g.trusted(u), u
print("ok")

import json, struct, tempfile                                           # a session against a fake modem
with tempfile.TemporaryDirectory() as d:
    d = Path(d); g.OFF, g.NOPOS, g.XTRA, g.FIX = d / "off", d / "nopos", d / "xtra", d / "fix"
    g.time = type("T", (), dict(time=lambda: NOW, time_ns=lambda: NOW * 10**9)); g.boot = lambda: 1000.
    g.clock_error = lambda: 1000
    out = []; g.log = lambda *a: out.append(" ".join(map(str, a)))
    g.FIX.write_text(json.dumps(dict(time=NOW - 3600, lat=.5, lon=-1.5)))
    calls = {}
    class Modem:
        def call(self, msg, body=b""):
            calls[msg] = body
            return {16: struct.pack("<QH", NOW, 100)}
    answers = []
    class Geoclue:                                                      # answers come one line at a time, as over the pipe
        stdout = type("P", (), dict(read=lambda s: answers.pop(0) if answers else None, fileno=lambda s: 0))()
        poll = kill = wait = lambda s: None
    g.subprocess = type("S", (), dict(Popen=lambda *a, **k: Geoclue(), PIPE=0, DEVNULL=0)); g.os = type("O", (), dict(set_blocking=lambda *a: None))
    g.HOME = d
    s = g.Session(); s.help(Modem()); assert list(s.todo) == ["network position"] and len(s.hints) == 1
    answers.append(b"[1.25, 2.25, 25000, %d]\n" % NOW); s.help(Modem()); assert s.todo and len(s.hints) == 1  # by IP: ignored
    answers.append(b"[1.25, 2.25, 240, %d]\n" % NOW); s.help(Modem()); assert s.hints[1] == (1.25, 2.25)
    assert g.sys.modules["gnss"].unpack(calls[0x39])[18] == struct.pack("<f", 3000)
    calls.clear(); s = g.Session(); s.todo.pop("network position"); s.help(Modem())
    assert set(calls) == {0x37, 0x38, 0x39} and not s.todo
    assert g.sys.modules["gnss"].unpack(calls[0x39])[18] == struct.pack("<f", 55000)
    s.look(nmea(n="00")); assert g.NOPOS.exists() and s.ttff is None    # echo of the hint: no more position hints
    s.look(nmea(pos="0040.000000,N,00130.000000,W")); assert s.ttff == 0 and json.loads(g.FIX.read_text())["lat"] == round(2 / 3, 6)
    s.end(); assert not any(x in " ".join(out) for x in ("0.5", "0.66", "-1.5", "1.25", "2.25", "0040"))
    s = g.Session(); s.help(Modem()); assert s.given["network position"] == "not needed" and not s.geoclue
    g.NOPOS.unlink(); s = g.Session(); s.help(Modem()); assert s.given["network position"] == "not needed"    # fresh satellite fix
    g.FIX.unlink(); s = g.Session(); s.help(Modem()); g.boot = lambda: 1016.; s.help(Modem()); assert not s.todo and not s.hints
    g.OFF.touch(); calls.clear(); g.Session().help(Modem()); assert not calls
print("session ok")
