#!/usr/bin/env python3
"""Where the lens of the stabiliser stands (BU24218GWL, OnePlus 6T, IMX519). As root, while the main camera runs (the chip has power only then).

lens.py test [OUT.csv]        no person needed, 20 s, phone at rest: puts the lens to known places and reads it back in every known way
lens.py record OUT.csv [S]    gyroscope and both axes of the lens, about 200 times a second, S seconds (default 10)
lens.py decode OUT.csv        record -> stdout: t_ns, gyro0, gyro1 (131 counts per deg/s), lens0, lens1 (chip units); works anywhere
lens.py on                    only gives the stabiliser back to the driver, for the case that `test` was killed with -9
lens.py check                 self-check without a phone

Axis 0 is up-down (gyro 0x6040), axis 1 sideways (gyro 0x6042). Latch: axis to 0x6060, wait for 0x6024 = 1, read 0x6062.
Read alone, 0x6062 has given the LOW byte of the position; the rest follows from its being continuous.
Writes only 0x6060, 0x6020, 0x6064-0x6067 (Motorola's open factory check) and 0x615e (program of the chip: it only asks for a word to read).
Nothing of it is kept without power. BUS, ADDR: as in i2c.py."""
import array, ctypes, fcntl, os, signal, struct, sys, time

OIS_ON, OIS_STATE = 0x009a0916, 0x00980900 + 0x1f01
LIMIT = 0x180          # the factory goes to 0x300; the stops are met at about 450
STEP, SETTLE = 32, .12


class Msg(ctypes.Structure): _fields_ = [('addr', ctypes.c_uint16), ('flags', ctypes.c_uint16), ('len', ctypes.c_uint16), ('buf', ctypes.c_char_p)]
class Data(ctypes.Structure): _fields_ = [('m', ctypes.POINTER(Msg)), ('n', ctypes.c_uint32)]


class Chip:
    def __init__(s): s.a = int(os.environ.get('ADDR', '0x3e'), 16); s.fd = os.open('/dev/i2c-' + os.environ.get('BUS', '16'), os.O_RDWR)
    def send(s, *parts):
        keep = [ctypes.create_string_buffer(p, len(p)) if isinstance(p, bytes) else ctypes.create_string_buffer(p) for p in parts]
        m = (Msg * len(parts))(*[Msg(s.a, 0 if isinstance(p, bytes) else 1, len(k), ctypes.cast(k, ctypes.c_char_p)) for p, k in zip(parts, keep)])
        fcntl.ioctl(s.fd, 0x707, Data(m, len(parts))); return keep[-1].raw
    def rd(s, r, n=1): return s.send(bytes([r >> 8, r & 255]), n)
    def wr(s, r, v): s.send(bytes([r >> 8, r & 255, v & 255]))


def ready(c, tries=50):
    for _ in range(tries):
        if c.rd(0x6024)[0] == 1: return 1
        time.sleep(.0002)
    return 0


def sensor():
    for d in sorted(os.listdir('/sys/class/video4linux')):
        if d.startswith('v4l-subdev') and 'imx519' in open(f'/sys/class/video4linux/{d}/name').read(): return os.open('/dev/' + d, os.O_RDWR)
    sys.exit('no imx519')


def ctrl(fd, nr, cid, size, value):    # nr: 71 reads, 72 sets
    b = array.array('B', struct.pack('<IIIq', cid, size, 0, value)); h = array.array('B', struct.pack('<IIIiIxxxxQ', 0, 1, 0, 0, 0, b.buffer_info()[0]))
    fcntl.ioctl(fd, 3 << 30 | 32 << 16 | ord('V') << 8 | nr, h)


def running(fd):
    out = (ctypes.c_int64 * 7)(); ctrl(fd, 71, OIS_STATE, 56, ctypes.addressof(out))
    if not out[0]: sys.exit('the stabiliser is not ready: start the main camera first and wait a second')


def back(c, fd):
    """Lens to the centre, then the driver sets its own mode and starts the loop, as at every change of the control."""
    try: c.wr(0x6020, 1); ready(c); time.sleep(.1)
    except OSError as e: print('the chip does not answer (camera closed?):', e, file=sys.stderr)
    ctrl(fd, 72, OIS_ON, 0, 0); ctrl(fd, 72, OIS_ON, 0, 1)


def place(c, x, y):
    for r, v in ((0x6064, x), (0x6066, y)):
        v = max(-LIMIT, min(LIMIT, v)) & 0xfff; c.wr(r, v >> 8); c.wr(r + 1, v); ready(c)


s16 = lambda b: int.from_bytes(b[:2], 'big', signed=True)
s8 = lambda b: b - 256 if b > 127 else b


def look(c):
    """Every way to read the position, all as raw numbers."""
    o = {'6058': s8(c.rd(0x6058)[0]), '6059': s8(c.rd(0x6059)[0])}
    for ax in (0, 1):
        c.wr(0x6060, ax); o[f'quick{ax}'] = c.rd(0x6062)[0]
    for ax in (0, 1):
        c.wr(0x6060, ax); o[f'ready{ax}'] = ready(c); time.sleep(.011)       # Motorola waits 11 ms
        o[f'6062.{ax}'] = c.rd(0x6062)[0]; o[f'6063.{ax}'] = c.rd(0x6063)[0]; o[f'pair{ax}'] = s16(c.rd(0x6062, 2))
        c.wr(0x615e, ax); ready(c); time.sleep(.002); o[f'615c.{ax}'] = c.rd(0x615c)[0]; o[f'615d.{ax}'] = c.rd(0x615d)[0]
        o[f'word{ax}'] = s16(bytes([o[f'615c.{ax}'], o[f'615d.{ax}']]))
    return o


def follow(low):
    """Whole numbers out of their low bytes. The most even way that stays between the stops (Viterbi over the multiples of 256)."""
    K = [256 * k for k in range(-3, 4)]; pen = lambda x: max(abs(x) - 560, 0) / 20
    J = [pen(low[0] + k) + abs(low[0] + k) / 200 for k in K]; trail = []
    for a, b in zip(low, low[1:]):
        N, B = [], []
        for k in K:
            j = min(range(7), key=lambda i: J[i] + min(((b + k - a - K[i]) / 25) ** 2, 60)); B.append(j); N.append(J[j] + min(((b + k - a - K[j]) / 25) ** 2, 60) + pen(b + k))
        J = N; trail.append(B)
    i = min(range(7), key=J.__getitem__); out = [low[-1] + K[i]]
    for v, B in zip(low[-2::-1], trail[::-1]): i = B[i]; out.append(v + K[i])
    return out[::-1]


def line(x, y):
    n = len(x); mx, my = sum(x) / n, sum(y) / n; xx = sum((a - mx) ** 2 for a in x); yy = sum((b - my) ** 2 for b in y); xy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    return (xy / xx, my - xy / xx * mx, xy * xy / xx / yy if yy else 0.) if xx else (0., my, 0.)


def judge(rows):
    print('%-8s %-24s %8s %8s %6s %8s' % ('channel', '', 'slope', 'zero', 'R2', 'friction')); good = []
    for name in ('6058', '6059', '6062.0', '6062.1', 'quick0', 'quick1', '6063.0', '6063.1', 'pair0', 'pair1', 'word0', 'word1'):
        for way in ('as is', 'followed') if name[:4] in ('6062', 'quic') else ('as is',):
            for ax in (0, 1):
                part = [r for r in rows if r['ax'] == ax]; v = [r[name] for r in part]; v = follow(v) if way == 'followed' else v; t = [r['at'] for r in part]; k, z, r2 = line(t, v)
                e = [b - k * a - z for a, b in zip(t, v)]; up = [q for q, r in zip(e, part) if r['dir'] > 0]; dn = [q for q, r in zip(e, part) if r['dir'] < 0]; gap = sum(up) / len(up) - sum(dn) / len(dn)
                if r2 > .5: good.append((r2, name, way, ax))
                print('%-8s %-24s %8.3f %8.1f %6.3f %8.1f' % (name, f'{way}, target of axis {ax}', k, z, r2, gap), '  <--' if r2 > .95 else '')
    print('not ready in time:', sum(2 - r['ready0'] - r['ready1'] for r in rows), 'of', 2 * len(rows)); return sorted(good, reverse=True)


def stairs(): w = list(range(0, LIMIT, STEP)) + list(range(LIMIT, -LIMIT, -STEP)) + list(range(-LIMIT, 1, STEP)); return [(v, 1 if i < LIMIT // STEP or i > 3 * LIMIT // STEP else -1) for i, v in enumerate(w)]


def test(c, out=None, settle=SETTLE):
    c.wr(0x6020, 1); ready(c); time.sleep(settle); rows = []; c.wr(0x6020, 4)
    if not ready(c): raise RuntimeError('mode 4 is not answered')
    for ax in (0, 1):
        place(c, 0, 0); time.sleep(settle)
        for v, d in stairs():
            place(c, v if ax == 0 else 0, v if ax else 0); time.sleep(settle); rows.append({'ax': ax, 'at': v, 'dir': d, **look(c)})
    if out:
        with open(out, 'w') as f: print(*rows[0], sep=',', file=f); [print(*r.values(), sep=',', file=f) for r in rows]
    return judge(rows)


def record(c, path, seconds):
    end = time.monotonic() + seconds; n = 0
    with open(path, 'w') as f:
        print('t_ns,g0hi,g0lo,g1hi,g1lo,t0_ns,ready0,low0,t1_ns,ready1,low1,b6058', file=f)
        while time.monotonic() < end:
            a = time.monotonic_ns(); g = [c.rd(0x6040 + i)[0] for i in range(4)]; r = [(a + time.monotonic_ns()) // 2, *g]
            for ax in (0, 1): c.wr(0x6060, ax); r.append(time.monotonic_ns()); r.append(ready(c, 5)); r.append(c.rd(0x6062)[0])
            print(*r, c.rd(0x6058)[0], sep=',', file=f); n += 1; time.sleep(.001)     # the sensor and the focus lens use this bus too
    print(n, 'readings, %.0f a second' % (n / seconds))


def decode(path):
    R = [[int(x) for x in l.split(',')] for l in open(path).read().splitlines()[1:]]; L = [follow([r[7] for r in R]), follow([r[10] for r in R])]
    miss = sum(abs(a / 8 - s8(r[11])) > 12 for a, r in zip(L[1], R)); print(f'axis 1 against 0x6058: {miss} of {len(R)} disagree', file=sys.stderr)
    for r, a, b in zip(R, *L): print(r[0], s16(bytes(r[1:3])), s16(bytes(r[3:5])), a, b, sep=',')


class Fake:
    """A chip as the recording of 27.12.2026 shows it; with friction."""
    def __init__(s): s.r = {0x6024: 1}; s.p = [0., 0.]; s.log = []
    def wr(s, r, v):
        s.r[r] = v & 255; s.log.append(r)
        if s.r.get(0x6020) == 4:
            for i in (0, 1):
                t = s.r.get(0x6064 + 2 * i, 0) << 8 | s.r.get(0x6065 + 2 * i, 0); t = t - 4096 if t > 2047 else t; s.p[i] += max(abs(t - s.p[i]) - 10, 0) * (1 if t > s.p[i] else -1)
    def rd(s, r, n=1):
        v = {0x6062: int(s.p[s.r.get(0x6060, 0)]) & 255, 0x6058: int(s.p[1]) >> 3 & 255}.get(r, s.r.get(r, 0)); return bytes([v]) * n


def check():
    import math
    true = [round(430 * math.sin(i / 9) * math.cos(i / 31)) for i in range(3000)]; assert follow([t & 255 for t in true]) == true
    c = Fake(); good = [g[1:] for g in test(c, settle=0)]; assert ('6062.0', 'followed', 0) in good and ('6062.1', 'followed', 1) in good and ('6058', 'as is', 1) in good and ('6062.0', 'followed', 1) not in good
    assert set(c.log) <= {0x6020, 0x6060, 0x6064, 0x6065, 0x6066, 0x6067, 0x615e}; assert max(v for v, _ in stairs()) == LIMIT == -min(v for v, _ in stairs()); print('check: ok')


def main(a):
    if not a or a[0] not in ('test', 'record', 'decode', 'on', 'check') or (a[0] in ('record', 'decode') and len(a) < 2): sys.exit(__doc__)
    if a[0] == 'check': return check()
    if a[0] == 'decode': return decode(a[1])
    fd = sensor(); c = Chip()
    if a[0] == 'on': return back(c, fd)
    running(fd)
    if a[0] == 'record': return record(c, a[1], float(a[2]) if len(a) > 2 else 10)
    def stop(*_): raise SystemExit('stopped')
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT): signal.signal(s, stop)
    try: test(c, a[1] if len(a) > 1 else None)
    finally:
        for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT): signal.signal(s, signal.SIG_IGN)
        back(c, fd); print('the stabiliser is on again')


if __name__ == '__main__': main(sys.argv[1:])
