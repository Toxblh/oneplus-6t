#!/usr/bin/python3
"""Проверка crash-report на поддельном корне; текст падений модема настоящий, с телефона 23.12.2026."""
import gzip
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FATAL = ("kernel: qcom-q6v5-mss 4080000.remoteproc: fatal error received: trm_rfm_path_srch.cpp:2267:"
         "LTE BandCombo not in RFC. 0x31 (numRx|numTx) RX 0xff9f7e78, TX 0xffffff78 (0-7:band0,etc)")
CRASH = "kernel: remoteproc remoteproc2: handling crash #1 in 4080000.remoteproc"
UP = "kernel: remoteproc remoteproc2: remote processor 4080000.remoteproc is now up"
SECRET = ["+7 916 123-45-67", "490154203237518", "55.755826, 37.617300", "64:a2:f9:00:11:22",
          "192.168.1.7", "$GPGGA,1,2,3"]


def case(journal, pstore=None, regs=None):
    root = tempfile.mkdtemp()

    def put(path, data):
        os.makedirs(os.path.dirname(root + path), exist_ok=True)
        with open(root + path, "wb") as f:
            f.write(data.encode())
    put("/journal", "\n".join(journal) + "\n")
    for name, text in (pstore or {}).items():
        put("/var/lib/systemd/pstore/" + name, text)
    if regs:
        put("/sys/kernel/debug/regmap/0-00/registers",
            "".join("%04x: %02x\n" % (a, regs.get(a, 0)) for a in range(0x900)))

    def go(*args):
        r = subprocess.run([sys.executable, HERE + "/crash-report", *args], text=True,
                           capture_output=True, env={**os.environ, "CRASH_ROOT": root})
        assert r.returncode == 0, r.stderr
        return r.stdout
    return root, go


def at(t, s):
    return "2026-12-23T%s+03:00 fajita %s" % (t, s)


# штатно, модем падал и поднялся
_, go = case([at("08:21:00", FATAL), at("08:21:01", CRASH), at("08:21:05", UP),
              at("08:28:29", FATAL), at("09:00:00", "systemd-journald[1]: Journal stopped")])
o = go()
assert "Прошлая загрузка: штатно" in o and "Падений модема: 2" in o, o
assert "BandCombo not in RFC" in o and o.count("НЕ ПОДНЯЛСЯ") == 1, o

# обрыв при восстановлении модема, как 08:16:06
_, go = case([at("08:16:00", FATAL), at("08:16:01", CRASH), at("08:16:06", UP)])
o = go()
assert "АВАРИЯ" in o and "при перезапуске модема" in o, o

# первый запуск модема при загрузке падением модема не считается
o = case([at("08:16:06", UP)])[1]()
assert "АВАРИЯ" in o and "при перезапуске модема" not in o and "Падений модема: 0" in o, o

# экран, как 06:14
o = case([at("06:14:49", "kernel: [drm:dpu] *ERROR* ctl start interrupt wait failed")])[1]()
assert "сбой экрана" in o, o

# сон
o = case([at("06:13:43", "kernel: PM: suspend exit"), at("06:13:50", "kernel: PM: suspend entry (s2idle)")])[1]()
assert "засыпании" in o, o

# паника в памяти, PMIC, личные данные; второй запуск старую запись не повторяет
root, go = case([at("10:00:00", "app: " + s) for s in SECRET],
                {"1/dmesg.txt": "<0>[ 12.345678] Kernel panic - not syncing: hung_task: blocked tasks\n",
                 "console-ramoops-0": "x " + SECRET[0]},
                {0x8C7: 0x80, 0x8C5: 2, 0x8C0: 1, 0x8C2: 1, 0x85A: 1, 0x85B: 0x80, 0x84A: 7, 0x84B: 0x80})
o = go()
assert "зависли" in o and "паника ядра" in o and "console-ramoops-0" in o, o
assert "PS_HOLD (сброс" in o and "«PS_HOLD»: тёплый, включён" in o and "громкость»: холодный" in o, o
for d, _, fs in os.walk(root + "/var/log/op6t-crash"):
    assert os.stat(d).st_mode & 0o077 == 0
    for f in fs:
        t = open(os.path.join(d, f)).read()
        assert os.stat(os.path.join(d, f)).st_mode & 0o077 == 0
        assert not [s for s in SECRET if s in t], t
        assert "12.345678" in t or "dmesg" not in f
assert "паника ядра" not in go()

# консоль из ramoops: паника после зависшего ядра; без паники, но тёплый сброс: сторож; чистая консоль штатному не мешает
o = case([at("10:00:00", "x")], {"console-ramoops-0": "[1] Watchdog detected hard LOCKUP on cpu 2\n[1] Kernel panic - not syncing: Hard LOCKUP\n"},
         {0x8C7: 0x80, 0x8C5: 2, 0x8C2: 2})[1]()
assert "застрял" in o and "Hard LOCKUP" in o and "целиком" not in o, o
o = case([at("10:00:00", "x")], {"console-ramoops-0": "[1] ok\n"}, {0x8C7: 0x80, 0x8C5: 2, 0x8C2: 2})[1]()
assert "аппаратного сторожа" in o and "не записана" not in o, o
assert "штатно" in case([at("09:00:00", "systemd-journald[1]: Journal stopped")], {"console-ramoops-0": "[1] ok\n"})[1]()

# дампы: 0600, не больше трёх, ядру сказано освободить
root, go = case([])
dev = root + "/sys/class/devcoredump/devcd1"
os.makedirs(dev)
for i in range(5):
    os.makedirs(root + "/var/log/op6t-crash/dumps", exist_ok=True)
    open(root + "/var/log/op6t-crash/dumps/2026010%d-x.gz" % i, "w").close()
open(dev + "/data", "w").write("ELF" * 1000)
go("save", "devcd1")
d = sorted(os.listdir(root + "/var/log/op6t-crash/dumps"))
new = root + "/var/log/op6t-crash/dumps/" + d[-1]
assert len(d) == 3 and gzip.open(new).read() == b"ELF" * 1000 and os.stat(new).st_mode & 0o777 == 0o600
assert open(dev + "/data").read() == "0"
print("ok")
