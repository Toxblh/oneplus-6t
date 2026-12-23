"""bands.py scan 1 7 40 | bands.py load 1,7,40 SECONDS MB. Restores the saved bands whatever happens. Root, on the phone."""
import json, os, re, signal, subprocess, sys, time
sys.path.insert(0, "/usr/local/lib")
ca = {}; exec(open("/usr/local/lib/ca-watch.py").read().split('if __name__')[0], ca)
SAVE = "/var/lib/op6t-bands.json"
def sh(*a, t=25):
    try: return subprocess.run(a, capture_output=True, text=True, timeout=t)
    except subprocess.TimeoutExpired: return subprocess.CompletedProcess(a, 1, "", "timeout")
def current(): return sorted(re.findall(r"current-bands\.value\[\d+\]\s*: (\S+)", sh("mmcli", "-m", "any", "-K").stdout))
def put(b): return sh("mmcli", "-m", "any", "--set-current-bands=" + "|".join(b))
def info(): return ca["carriers"](sh("qmicli", "-d", "qrtr://0", "-p", "--nas-get-lte-cphy-ca-info", t=6).stdout)
def log(*a): print(time.strftime("%T"), *a, flush=True)
def restore():
    want = json.load(open(SAVE))
    for _ in range(30):
        put(want)
        if current() == want: return log("диапазоны возвращены,", len(want))
        time.sleep(4)
    log("НЕ ВОЗВРАЩЕНЫ")
if sys.argv[1] == "restore": restore(); sys.exit()
if "No calls" not in (lambda r: r.stdout + r.stderr)(sh("mmcli", "-m", "any", "--voice-list-calls")): sys.exit("звонок")
if not os.path.exists(SAVE):
    b = current(); assert len(b) > 10, b
    json.dump(b, open(SAVE, "w"))
signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
try:
    log("сейчас", info(), "диапазонов", len(current()))
    if sys.argv[1] == "scan":
        for n in sys.argv[2:]:
            r = put(["eutran-" + n]); seen = "-"; t = time.time()
            while time.time() < t + 18:
                time.sleep(2); seen = info()
                if seen.startswith("B%s/" % n): break
            q = sh("qmicli", "-d", "qrtr://0", "-p", "--nas-get-signal-info", t=6).stdout
            log("только B" + n, "->", seen, r.stderr.strip()[:80], "RSRP", *re.findall(r"RSRP: '([^']+)'", q), "SNR", *re.findall(r"SNR: '([^']+)'", q))
    else:
        bs = ["eutran-" + n for n in sys.argv[2].split(",")]
        if len(sys.argv) > 7: put(["eutran-" + sys.argv[7]]); time.sleep(6); log("старт", info())
        put(bs); time.sleep(4); log("после выбора", info())
        dev = sys.argv[5]; p = subprocess.Popen(["curl", "-s", "-o", "/dev/null", "-w", "%{size_download} байт %{speed_download} Б/с %{errormsg}\n", "--interface", dev, "-m", sys.argv[3], "-r", "0-%d" % (int(sys.argv[4]) * 10**6), sys.argv[6]], stdout=subprocess.PIPE, text=True)
        last = None
        while p.poll() is None:
            n = info()
            if n != last: log("нагрузка:", n); last = n
            time.sleep(.7)
        log(p.stdout.read().strip())
finally: restore()
