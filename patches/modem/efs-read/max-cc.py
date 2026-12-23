"""DOES NOT TAKE EFFECT YET, see ../README.md. max-cc.py show | N | off: how many LTE carriers the modem may combine (max_cc_supported, one byte; read at boot).
Writes the modem EFS: only with patches/volte/efs-files.sh on, when the EFS is a copy in files. Needs diag-router. Root."""
import os, struct, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from efsro import q
from efswalk import lsd, read
D = "/nv/item_files/modem/lte/rrc/cap/"
F = D + "max_cc_supported"


def mode(p):
    e, m = struct.unpack_from("<iI", q(15, p.encode() + b"\0"))
    return None if e else oct(m)


def put(p, data):
    q(8, p.encode() + b"\0")   # an existing plain file would keep its type
    # O_WRONLY|O_CREAT|O_TRUNC|O_ITEMFILE: an item file, like its neighbours
    f, e = struct.unpack_from("<ii", q(2, struct.pack("<ii", 0o1001101, 0o777) + p.encode() + b"\0"))
    if f < 0: sys.exit("open: errno %d" % e)
    r = q(5, struct.pack("<iI", f, 0) + data)
    c = q(3, struct.pack("<i", f))
    if r is None or struct.unpack_from("<iIii", r)[2:] != (len(data), 0) or struct.unpack_from("<i", c)[0]: sys.exit("write failed: %r %r" % (r, c))
    if mode(p) != mode(D + "diff_fdd_tdd_fgi_enable"): sys.exit("wrong file type: " + str(mode(p)))


for _ in range(20):
    if isinstance(lsd(D.rstrip("/")), list): break
    time.sleep(1)
else: sys.exit("modem did not register its file commands")
a = sys.argv[1]
if a != "show" and "/var/lib/rmtfs-volte" not in subprocess.run(["pgrep", "-a", "rmtfs"], capture_output=True, text=True).stdout:
    sys.exit("rmtfs works on the real partitions: refusing to write")
if a == "off": print("unlink:", q(8, F.encode() + b"\0").hex())
elif a != "show":
    assert 1 <= int(a) <= 5
    put(F, bytes([int(a)]))
v = read(F, 1)
print("max_cc_supported =", v and v.hex(), "mode", mode(F), "| neighbour", mode(D + "diff_fdd_tdd_fgi_enable"))
