#!/usr/bin/python3
"""UFS clock scaling against device commands: the deadlock of 27.12.2026 (patches/kernel/0066).

  sudo ./ufs-scale-test.py [SECONDS]   45 s by default; only on a kernel with the fix (#14)
  sudo ./ufs-scale-test.py --dry       4 s, no scaling at all: checks the script, safe on any kernel

WITHOUT THE FIX THE STORAGE STOPS FOR GOOD. The watchdog of the script then writes "UFS-SCALE-TEST: HUNG" and the
stacks to the kernel log and panics, so that the phone comes back by itself and the log survives in pstore.
Everything the watchdog needs is opened before the start: nothing may touch the disk by then.
Exit code: 0 passed, 1 failed, 2 not enough scalings to say anything.
"""
import ctypes, os, sys, threading, time

UFS = "/sys/bus/platform/devices/1d84000.ufshc/"
FREQ = "/sys/class/devfreq/1d84000.ufshc/"
TRACE = "/sys/kernel/tracing/instances/ufs-scale-test"
FILE = "/var/tmp/ufs-scale-test.bin"
QUERIES = ["attributes/exception_event_status", "attributes/bkops_status", "flags/bkops_enable",
           "health_descriptor/eol_info", "device_descriptor/number_of_luns", "attributes/current_power_mode"]
STALL = 15  # s without a single device command or a single scaling request; a healthy one takes milliseconds
WANTED = 300

dry = "--dry" in sys.argv
args = [a for a in sys.argv[1:] if not a.startswith("-")]
seconds = 4 if dry else int(args[0]) if args else 45
stop = threading.Event()
count = {"query": 0, "scale": 0, "enable": 0, "write": 0}
errors = []


def get(path):
    with open(path) as f:
        return f.read().strip()


def put(path, value):
    fd = os.open(path, os.O_WRONLY)
    try:
        os.write(fd, str(value).encode())
    finally:
        os.close(fd)


def loop(name, step):
    def run():
        i = 0
        while not stop.is_set():
            try:
                step(i)
                count[name] += 1
            except OSError as e:
                errors.append(f"{name}: {e}")
                time.sleep(.01)
            i += 1
    t = threading.Thread(target=run, name=name, daemon=True)
    t.start()
    return t


def query(i):
    get(UFS + QUERIES[i % len(QUERIES)])


def scale(i):  # both ends of the range at once: devfreq has to go there now, whatever the load is
    lo, hi = (low, low) if i % 2 else (high, high)
    for name, value in (("min_freq", low), ("max_freq", hi), ("min_freq", lo)):
        put(FREQ + name, value)
    time.sleep(.002)


def enable(i):
    time.sleep(.5)
    put(UFS + "clkscale_enable", 0)
    put(UFS + "clkscale_enable", 1)


block = os.urandom(1 << 20)


def write(i):  # always the same 32 MB; the pauses let the queue run dry
    os.pwrite(fd, block, (i % 32) << 20)
    if i % 8 == 7:
        os.fdatasync(fd)
        time.sleep(.02)


if os.geteuid():
    sys.exit("root needed")
number = os.uname().version.split()[0]
if not dry and (int(number[1:]) < 14 or not os.uname().release.endswith(".op6t1")):
    sys.exit(f"kernel {number} has no fix, the storage would hang; only --dry here")
steps = [int(f) for f in get(FREQ + "available_frequencies").split()]
low, high = min(steps), max(steps)
was = {FREQ + "min_freq": get(FREQ + "min_freq"), FREQ + "max_freq": get(FREQ + "max_freq"), UFS + "clkscale_enable": get(UFS + "clkscale_enable")}
if dry and was[UFS + "clkscale_enable"] != "0":
    sys.exit("clkscale_enable is 1: even --dry waits for ufs-no-clkscale.service")

kmsg = os.open("/dev/kmsg", os.O_WRONLY)
sysrq = os.open("/proc/sysrq-trigger", os.O_WRONLY)
fd = os.open(FILE, os.O_RDWR | os.O_CREAT, 0o600)
if not dry:
    os.makedirs(TRACE, exist_ok=True)
    put(TRACE + "/buffer_size_kb", 2048)
    put(TRACE + "/events/ufs/ufshcd_profile_clk_scaling/enable", 1)
    put(UFS + "clkscale_enable", 1)
ctypes.CDLL(None).mlockall(3)

threads = [loop("query", query) for _ in range(4)] + [loop("write", write)]
if not dry:
    threads += [loop("scale", scale), loop("enable", enable)]
watched = ["query"] if dry else ["query", "scale"]
last, seen, start = dict(count), time.monotonic(), time.monotonic()
while time.monotonic() - start < seconds:
    time.sleep(.5)
    now = time.monotonic()
    if any(count[k] == last[k] for k in watched):
        if now - seen > STALL:
            os.write(kmsg, f"<0>UFS-SCALE-TEST: HUNG after {now - start:.0f} s, {count}\n".encode())
            os.write(1, f"HUNG {count}\n".encode())
            os.write(sysrq, b"w")
            time.sleep(3)
            if not dry:
                os.write(sysrq, b"c")
            os._exit(1)
    else:
        last, seen = dict(count), now

stop.set()
for t in threads:
    t.join(20)
stuck = [t.name for t in threads if t.is_alive()]
done = bad = 0
if not dry:
    lines = [l for l in get(TRACE + "/trace").splitlines() if "took" in l]
    done, bad = sum(l.endswith("err 0") for l in lines), sum(not l.endswith("err 0") for l in lines)
    put(TRACE + "/events/ufs/ufshcd_profile_clk_scaling/enable", 0)
    os.rmdir(TRACE)
    put(FREQ + "min_freq", low)
    put(FREQ + "max_freq", was[FREQ + "max_freq"])
    put(FREQ + "min_freq", was[FREQ + "min_freq"])
    put(UFS + "clkscale_enable", was[UFS + "clkscale_enable"])
os.close(fd)
os.unlink(FILE)
print(f"kernel {number}, {seconds} s: {count}, real scalings {done} (+{bad} given up), errors {len(errors)} {sorted(set(errors))[:4]}")
if stuck:
    sys.exit(f"FAILED: threads still waiting: {stuck}")
if not dry and done < WANTED:
    print(f"NOT PROVEN: fewer than {WANTED} scalings")
    sys.exit(2)
print("dry run is fine" if dry else "PASSED")
