"""prune-ca.py show | write FILE | off: which carrier combinations the modem may offer (prune_ca_combos, read at boot).
What is not in the list is not offered. ca-russia.txt is OnePlus' own list for Russia, out of carrier_policy.xml of the MBN Oversea-Commercial_DS,
lost when VoLTE changed the MBN. Writes the modem EFS: only while it is a copy in files (patches/volte/efs-files.sh on). Needs diag-router. Root."""
import os, struct, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from efsro import q
from efswalk import lsd, read
D = "/nv/item_files/modem/lte/rrc/cap/"
F = D + "prune_ca_combos"
FL = 0o1101   # O_WRONLY|O_CREAT|O_TRUNC


def mode(p):
    e, m = struct.unpack_from("<iI", q(15, p.encode() + b"\0"))
    return None if e else m


def write(p, data):
    """EFS2 PUT makes an item file. Body: length u32, flags u32, sequence u16, data, path; answer: sequence u16, errno i32"""
    r = q(38, struct.pack("<IIH", len(data), FL, 7) + data + p.encode() + b"\0")
    m = mode(p); got = m and read(p, len(data) + 8)
    print("PUT ->", r and r.hex(), "mode", m and oct(m), "same" if got == data else "differs")
    return got == data   # a small one becomes an item file (0160777), one of 820 bytes a plain file: the modem decides


for _ in range(20):
    if isinstance(lsd(D.rstrip("/")), list): break
    time.sleep(1)
else: sys.exit("modem did not register its file commands")
a = sys.argv[1]
if a != "show" and "/var/lib/rmtfs-volte" not in subprocess.run(["pgrep", "-a", "rmtfs"], capture_output=True, text=True).stdout:
    sys.exit("rmtfs works on the real partitions: refusing to write")
if a == "off": print("unlink:", q(8, F.encode() + b"\0").hex())
elif a == "write":
    data = open(sys.argv[2], "rb").read().strip()
    assert data.endswith(b";") and len(data) < 2000
    if not write(D + "op6t_test", b"7A-3A-0;"): sys.exit("PUT does not work: nothing written")
    q(8, (D + "op6t_test").encode() + b"\0")
    if not write(F, data): sys.exit("write failed")
m = mode(F); v = m and read(F, 2000)
print("prune_ca_combos:", "absent" if not m else "%s, %d bytes, %d combinations" % (oct(m), len(v), v.count(b";")))
