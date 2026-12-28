#!/usr/bin/env python3
"""Builds an IPE frame recipe (icp-ipe.h) for the SDM845.

The striping library and the maths that turns factory tuning into registers live in the phone's own
camera.qcom.so, which is closed and is NOT part of this repository. Take it and the tuning files from
your phone; this script runs a few of its functions in an emulator. Do not publish what it writes.

  ipe_recipe.py --lib camera.qcom.so --size 1920x1080 -o plain.bin
  ipe_recipe.py --lib camera.qcom.so --tuning com.qti.tuned.semco_imx519.bin --gain 4 \\
                --anr --tf --asf --ica -o full.bin
  ipe_recipe.py --set-ica full.bin 1 0 8  0 1 0  0 0 1     # a new matrix, no library needed
  ipe_recipe.py --set-gamma full.bin curve.txt              # other curves, no library needed
  ipe_recipe.py --test

Needs python3-unicorn and python3-pyelftools (not for --set-ica).
"""
import argparse, hashlib, math, struct, sys

LIB_SHA = '9b4ef981c6d19ffccdf3a100f1201eca029320417bb8ae34f6314d5cd4214292'   # OxygenOS 11.1.2.2, 32 bit
MAGIC, VERSION, HEADER = 0x52455049, 1, 40
CFGIO, IQ = 0x4b8, 0xa04
NV12, P010, TP10, PD10 = 20, 19, 18, 10
# enum ipe_prog_set, program types of the firmware
PRELTM, POSTLTM, ANR, TF, ICA1, ICA2 = 0, 1, 2, 6, 10, 11
T_ICA1, T_ICA2, T_GAMMA, T_ASF_LUT, T_ANR, T_TF, T_GENERIC = 9, 10, 12, 14, 18, 19, 20

u32 = lambda b, o=0: struct.unpack_from('<I', b, o)[0]
fbits = lambda x: struct.unpack('<I', struct.pack('<f', x))[0]
words = lambda *v: struct.pack('<%dI' % len(v), *[x & 0xffffffff for x in v])


# --------------------------------------------------------------------------- ICA perspective

def ica_float(x):
    """float of the ICA: signed 16 bit mantissa, 6 bit exponent, value = mantissa * 2^(exponent - 15)"""
    if not x: return 0
    e = math.floor(math.log2(abs(x))) + 1
    m = math.floor(x * 2.0 ** (15 - e) + .5)
    if abs(m) == 32768: m, e = m // 2, e + 1
    if e > 31: m, e = (32767 if x > 0 else -32767), 31
    if e < -32: return 0
    return (m & 0xffff) | (e & 0x3f) << 16


def ica_table(mats, w, h, ow, oh):
    """72 words for up to 9 homographies in pixels (output ow x oh -> input w x h), one per horizontal band.
    The warp makes a frame of the input size, a scaler follows. The same as ipe_ica_band() of icp-ipe.h"""
    sx, sy, t = 8192 / w, 6144 / h, []
    w, h = min(w, h * ow / oh), min(h, w * oh / ow)     # the origin: the middle of the top left part with the proportions of the output
    a, b = ow / w, oh / h; cx, cy = w / 2, h / 2
    for m in mats:
        m = [v for i in (0, 3, 6) for v in (m[i] * a, m[i + 1] * b, m[i] * (a / 2 - .5) + m[i + 1] * (b / 2 - .5) + m[i + 2])]
        for i in (0, 3, 6): m[i + 2] += m[i] * cx + m[i + 1] * cy
        m = [m[i] - cx * m[i + 6] for i in range(3)] + [m[i + 3] - cy * m[i + 6] for i in range(3)] + m[6:]
        m = [v / m[8] for v in m]
        t += [ica_float(v) for v in (m[0], m[1] * sx / sy, m[2] * sx, m[3] * sy / sx, m[4], m[5] * sy, m[6] / sx, m[7] / sy)]
    return words(*t, *[0] * (72 - len(t)))


def crop(w, h, ow, oh):
    """the middle of the input with the proportions of the output"""
    s = min(w / ow, h / oh)
    return [s, 0, (w - 1 - s * (ow - 1)) / 2, 0, s, (h - 1 - s * (oh - 1)) / 2, 0, 0, 1]


def set_ica(rec, mats):
    """replace the matrices of a recipe made with --ica; same number of bands"""
    rec = bytearray(rec)
    iq, progs, n = u32(rec, 16), *struct.unpack_from('<2I', rec, 32)
    assert u32(rec, iq + 0xb4) and u32(rec, iq + 0xbc) == len(mats), 'the recipe was made for another number of matrices'
    cfg = u32(rec, 12)
    for i in range(n):
        s, _, off, _ = struct.unpack_from('<4I', rec, progs + 16 * i)
        if s == ICA1: o = u32(rec, off + 4); rec[o:o + 288] = ica_table(mats, *struct.unpack_from('<2I', rec, cfg + 4), *struct.unpack_from('<2I', rec, cfg + 8 * 0x54 + 4))
    return bytes(rec)


# --------------------------------------------------------------------------- tone after the cleaning

# The cleaned picture becomes RGB, each colour goes through a curve of its own, and it becomes Y, Cb, Cr again (BT.709).
# The RGB is 64..940 like the luma it comes from: at 0..1023 noise near black would be cut off, and black get brighter.
# And it is pale, PALE of the colour: a curve of red, green and blue is meant to be one of light, but changes strong colours in
# their own way; the paler they are when they pass, the less. The way back makes them as strong again.
# With weights the chroma suppression follows: colour times a weight by the luma that came out, LIFT times stronger before it, as
# it can only take away. [P] what CS does with chroma below its lower threshold was read out of the tuning, not seen on the phone.
PALE, LIFT = 1 / 4, 1.5
CST = ((1, -.1873, -.4681), (1, 1.8556, 0), (1, 0, 1.5748))        # G, B, R of Y, Cb, Cr
CE = (54, 183, 19, 131, -59, 131, -23)      # /256: Y of R, G, B; Cb = a((B-G) + b(R-G)), Cr = c((R-G) + d(B-G))
KNEES = [0, 64] + [round(64 + 876 * (i / 12) ** 1.7) for i in range(1, 13)] + [980, 1023]      # luma of the weights

def cst_regs():
    o = []
    for row in CST:
        c = [round(1024 * v * (PALE * 876 / 896 if i else 1)) & 0x1fff for i, v in enumerate(row)]
        o += [c[0] | c[1] << 16, c[2], 512 if len(o) else 0, 1023 << 16]     # offset of what comes in: one number a row, for Y, Cb and Cr
    return o


def ce_regs(lift=1):
    r, g, b, a, db, c, dr = (round(v * (lift / PALE if i in (3, 5) else 1)) & 0xfff for i, v in enumerate(CE))
    return [r | g << 16, b, a | a << 16, db | db << 16, c | c << 16, dr | dr << 16, 512, 512]


def gamma_table(curve):
    """256 words for a curve given at equal steps from black (16 of 255) to white (235): value | what the next one has more << 10.
    Below black and above white it goes on by 1:1"""
    n = len(curve) - 1; v = []
    for i in range(257):
        x = (4 * i - 64) / 876; q = min(int(max(x, 0) * n), n - 1); f = min(max(x, 0), 1) * n - q
        v.append(min(max(math.floor(64.5 + 876 * (curve[q] + f * (curve[q + 1] - curve[q]) + min(x, 0) + max(x - 1, 0))), 0), 1024 if i == 256 else 1023))
    return words(*[a | (min(max(b - a, -512), 511) & 1023) << 10 for a, b in zip(v, v[1:])])


def cs_regs(weight):
    """42 words from 0x6668: colour times weight, given at equal steps of luma from black to white, 0..LIFT"""
    n = len(weight) - 1; w = []
    for y in KNEES: x = min(max((y - 64) / 876, 0), 1) * n; q = min(int(x), n - 1); w.append(min(max(round(1024 / LIFT * (weight[q] + (x - q) * (weight[q + 1] - weight[q]))), 0), 1024))
    pair = lambda v: [a | b << 16 for a, b in zip(v[::2], v[1::2])]
    # all chroma is below the lower threshold, 511 of 512; the last two registers: no more digits for the inverses
    return pair(KNEES) + pair(w) + pair([511] * 16) + pair([4095] * 16) + pair([-(-16384 // (b - a)) if b - a > 4 else 4095 for a, b in zip(KNEES, KNEES[1:])] + [0]) + [0, 0]


def gamma_curves(path):
    """lines "output", "R G B" or "R G B weight", 0..1, for inputs (weight: results) at equal steps from black to white -> R, G, B
    and maybe weight; no file: nothing changes. R, G and B are the pale ones: 1/4 of what they differ from luma"""
    if not path: return [[0, 1]] * 3
    t = [[float(x) for x in l.split('#')[0].split()] for l in open(path)]; t = [l * 3 if len(l) == 1 else l for l in t if l]
    assert len(t) > 1 and all(len(l) == len(t[0]) in (3, 4) and all(-.1 <= x <= 1.5 for x in l) for l in t), 'two lines or more, of 1, 3 or 4 numbers 0..1'
    return [list(c) for c in zip(*t)]


def set_gamma(rec, curves):
    """replace the curves of a recipe made with --gamma"""
    rec = bytearray(rec); o = gamma_at(rec); assert o, 'the recipe was made without --gamma'
    for a, c in zip(o, (1, 2, 0)): rec[a:a + 1024] = gamma_table(curves[c])
    at = cs_at(rec); assert bool(at) == (len(curves) == 4), 'made with weights and set without, or the other way round'
    if at: rec[at:at + 168] = words(*cs_regs(curves[3]))
    return bytes(rec)


def cs_at(rec):
    """where the 42 words of the weights lie, None: the recipe has none"""
    progs, n = struct.unpack_from('<2I', rec, 32)
    for i in range(n):
        o = u32(rec, progs + 16 * i + 8)
        if u32(rec, o) == (3 << 24 | 42) and u32(rec, o + 4) == 0x6668: return o + 8


def gamma_at(rec):
    """where the tables of G, B and R lie, None: the recipe has none"""
    progs, n = struct.unpack_from('<2I', rec, 32)
    for i in range(n):
        _, ty, off, _ = struct.unpack_from('<4I', rec, progs + 16 * i)
        if ty == T_GAMMA: return [u32(rec, off + 12 * k + 4) for k in range(3)]


# --------------------------------------------------------------------------- factory tuning file

class Tuning:
    """Chromatix container: 64-byte symbols {id, name[32], ..., offset, size}, then the data"""
    def __init__(s, path):
        s.d = open(path, 'rb').read(); s.sym = {}; s.order = []; o = 0xc4
        assert s.d[:13] == b'QTI Chromatix', 'not a tuning file'
        while s.d[o + 4:o + 5].isalnum() and all(c == 0 or 32 <= c < 127 for c in s.d[o + 4:o + 36]):
            i = u32(s.d, o); s.sym[i] = (s.d[o + 4:o + 36].split(b'\0')[0].decode(), *struct.unpack_from('<2I', s.d, o + 56)); s.order.append(i); o += 64
        s.base = o
    def data(s, i): _, o, n = s.sym[i]; return s.d[s.base + o:s.base + o + n]
    def module(s, name, gain, mode=0):
        """mode of a module, 0: the default, 1: video of the first sensor mode that has one (IMX519)
        -> (its fixed part, the region tuned for the sensor gain nearest to `gain`)"""
        root = s.data([i for i in s.order if s.sym[i][0] == name][mode]); d = root
        while True:
            # every level: records {trigger ranges, count, first child}; only the light level has several
            i = u32(d, len(d) - 4); d = s.data(i)
            if s.sym[i][0].endswith('_aec_data') and 'hdr' not in s.sym[i][0]: break
        inline = name.startswith('asf'); n = 0xfe8 if inline else 24
        recs = [d[o:o + n] for o in range(0, len(d) - n + 1, n)]
        # ponytail: nearest record, the factory blends two neighbours; add when the step is visible
        r = min(recs, key=lambda r: abs(math.log2(gain / math.sqrt(math.prod(struct.unpack_from('<2f', r, 8))))))
        return root, r[16:] if inline else s.data(u32(r, 20))


# --------------------------------------------------------------------------- the phone's library in an emulator

B, HEAP, STK, STUB = 0x10000000, 0x40000000, 0x60000000, 0x70000000

class Lib:
    """camera.qcom.so with a stubbed libc. Register writes land in rec: ('reg', reg, words) | ('dmi', reg, bank, bytes)"""
    CAPTURE = REGS, DMI, LOG1, LOG2, LOG3, CMDBUF, USED = 0x275540, 0x275888, 0x223e9c, 0x223e88, 0x89144, 0x2489b0, 0x8fd64
    _round = staticmethod(lambda x: math.copysign(math.floor(abs(x) + .5), x))
    MATH = dict(floor=math.floor, ceil=math.ceil, log2=math.log2, log=math.log, log10=math.log10, exp=math.exp, sqrt=math.sqrt, pow=math.pow,
                round=_round.__func__, fabs=abs, fmin=min, fmax=max, sin=math.sin, cos=math.cos, tan=math.tan, atan=math.atan, fmod=math.fmod,
                exp2=lambda x: 2.0 ** x)
    TWO = ('pow', 'fmin', 'fmax', 'fmod')

    def __init__(s, blob):
        import io, unicorn as U, unicorn.arm_const as A
        from elftools.elf.elffile import ELFFile
        s.A = A; s.uc = u = U.Uc(U.UC_ARCH_ARM, U.UC_MODE_THUMB); u.ctl_set_cpu_model(A.UC_CPU_ARM_MAX)
        for a, n in ((B, 0x700000), (HEAP, 0x2000000), (STK, 0x200000), (STUB, 0x10000)): u.mem_map(a, n)
        e = ELFFile(io.BytesIO(blob)); s.names = []; s.rec = []; s.hp = HEAP; idx = {}; ds = e.get_section_by_name('.dynsym')
        for p in e.iter_segments():
            if p['p_type'] == 'PT_LOAD': u.mem_write(B + p['p_vaddr'], p.data())
        for n in ('.rel.dyn', '.rel.plt'):
            for r in e.get_section_by_name(n).iter_relocations():
                a, t = B + r['r_offset'], r['r_info_type']
                if t == 23: u.mem_write(a, words(s.rd(a)[0] + B)); continue
                y = ds.get_symbol(r['r_info_sym'])
                if y['st_shndx'] != 'SHN_UNDEF': v = B + y['st_value']
                else:
                    if y.name not in idx: idx[y.name] = len(s.names); s.names.append(y.name)
                    v = STUB + 4 * idx[y.name]
                u.mem_write(a, words(v + (s.rd(a)[0] if t == 2 else 0)))
        u.mem_write(STUB, words(0xe12fff1e) * len(s.names)); s.end = STUB + 0x8000; u.mem_write(s.end, b'\xfe\xe7' * 2)
        u.hook_add(U.UC_HOOK_CODE, s.libc, begin=STUB, end=STUB + 0x7fff)
        for a in s.CAPTURE: u.mem_write(B + a, b'\x70\x47'); u.hook_add(U.UC_HOOK_CODE, s.capture, begin=B + a, end=B + a)
        u.reg_write(A.UC_ARM_REG_C1_C0_2, 0xf << 20); u.reg_write(A.UC_ARM_REG_FPEXC, 1 << 30)
        # a module object, its input and the buffers the input points to
        s.this, s.inp, s.iq, s.cmd, s.lut = (s.alloc(n) for n in (0x8000, 0x6000, IQ, 0x100, 0x10000))
        s.wr(s.cmd, *[s.cmd] * 64); s.wr(s.inp + 0x928, s.alloc(0x4000), s.iq, s.cmd)

    def alloc(s, n): a = s.hp; s.hp += (n + 63) & ~63; return a
    def put(s, b): a = s.alloc(len(b)); s.uc.mem_write(a, bytes(b)); return a
    def wr(s, a, *v): s.uc.mem_write(a, words(*v))
    def rd(s, a, n=1): return struct.unpack('<%dI' % n, s.uc.mem_read(a, 4 * n))
    def r(s, i): return s.uc.reg_read(s.A.UC_ARM_REG_R0 + i)
    def ret(s, *v):
        for i, x in enumerate(v): s.uc.reg_write(s.A.UC_ARM_REG_R0 + i, x & 0xffffffff)
    def dbl(s, i): return struct.unpack('<d', words(s.r(2 * i), s.r(2 * i + 1)))[0]
    def retd(s, v): s.ret(*struct.unpack('<2I', struct.pack('<d', v)))

    def capture(s, u, a, *_):
        a -= B; r = s.r; ret = 0
        if a == s.REGS: s.rec.append(('reg', r(1), s.rd(r(3), r(2))))
        elif a == s.DMI: off, n = s.rd(u.reg_read(s.A.UC_ARM_REG_SP), 2); s.rec.append(('dmi', r(1), r(2) & 255, bytes(u.mem_read(s.lut + off, n))))
        elif a == s.CMDBUF: ret = s.lut
        s.ret(ret)

    def libc(s, u, a, *_):
        n, r = s.names[(a - STUB) // 4], s.r; f = n[:-1]
        if n in ('malloc', '_Znwj', '_Znaj'): s.ret(s.alloc(r(0)))
        elif n == 'calloc': s.ret(s.alloc(r(0) * r(1)))
        elif n in ('memalign', 'aligned_alloc'): s.ret(s.alloc(r(1)))
        elif n == 'posix_memalign': s.wr(r(0), s.alloc(r(2))); s.ret(0)
        elif n in ('free', '__cxa_finalize'): pass
        elif n.startswith('__aeabi_memclr'): u.mem_write(r(0), bytes(r(1)))
        elif n.startswith('__aeabi_memset'): u.mem_write(r(0), bytes([r(2) & 255]) * r(1))
        elif n in ('memset', '__memset_chk'): u.mem_write(r(0), bytes([r(1) & 255]) * r(2))
        elif n.startswith(('__aeabi_memcpy', '__aeabi_memmove')) or n in ('memcpy', 'memmove', '__memcpy_chk', '__memmove_chk'):
            u.mem_write(r(0), bytes(u.mem_read(r(1), r(2))))
        elif n == 'memcmp': x, y = (bytes(u.mem_read(r(i), r(2))) for i in (0, 1)); s.ret((x > y) - (x < y))
        elif n == 'abs': s.ret(abs(r(0) - (r(0) >> 31 << 32)))
        elif n == 'frexp': m, e = math.frexp(s.dbl(0)); s.wr(r(2), e); s.retd(m)
        elif n == 'ldexp': s.retd(math.ldexp(s.dbl(0), r(2) - (r(2) >> 31 << 32)))
        elif n in s.MATH: s.retd(s.MATH[n](*[s.dbl(i) for i in range(1 + (n in s.TWO))]))
        elif n[-1] == 'f' and f in s.MATH: s.ret(fbits(s.MATH[f](*[struct.unpack('<f', words(r(i)))[0] for i in range(1 + (f in s.TWO))])))
        elif n in ('printf', 'puts', 'putchar'): s.ret(0)      # assertion texts; the callers check return codes
        else: raise RuntimeError('camera.qcom.so wants ' + n)

    def call(s, fn, *args):
        sp = STK + 0x180000; s.wr(sp, *args[4:]); s.ret(*args[:4]); w = s.uc.reg_write
        w(s.A.UC_ARM_REG_SP, sp); w(s.A.UC_ARM_REG_LR, s.end); s.uc.emu_start((B + fn) | 1, s.end, timeout=60_000_000)
        assert s.uc.reg_read(s.A.UC_ARM_REG_PC) == s.end, 'stuck in %#x' % fn
        return s.r(0)

    # Below: functions of this very build of the library, hence the checksum.

    def striping(s, cfgio, iq):
        out = s.alloc(12); rc = s.call(0x2db060, s.put(cfgio), 0, 0x10700, 0x20000, out, out + 4, out + 8)
        assert not rc, 'the striping library refused the formats: %d' % rc
        ctx, size, cdm = s.rd(out, 3); q = s.put(iq); strip = s.alloc(size)
        rc = s.call(0x2db3a4, ctx, s.put(words(q, q, q + 0xc0, q, q + 0xc0, 1)), strip, s.alloc(64))
        assert not rc, 'the striping library refused the settings: %d' % rc
        return bytes(s.uc.mem_read(strip, size)), cdm

    def oem(s, cct, reserve, section, *parts):
        """a tuning structure as the calculation functions expect it"""
        o = s.alloc(0x7000); s.wr(o + section, 1, 1); s.uc.mem_write(o + cct, parts[0]); s.uc.mem_write(o + reserve, parts[1]); s.wr(s.inp + 0x9c4, o)

    @staticmethod
    def stronger(tuning, luma, limits, chroma, radius=0):
        """The full pass of the factory does not clean light at all: the radius of its filter is 0 there and 4 in the passes of the small
        pictures. luma: the radius, 0..4; limits, chroma: times what may differ in a neighbour that is averaged, for light and for colour"""
        root, cct = map(bytearray, tuning); put = lambda b, o, f, v: struct.pack_into('<' + f, b, o, v)
        if luma: put(cct, 8 + 4 * 12, 'f', luma); put(root, 0x40 + 4 * 16, 'I', 0)      # and the even weights of the small passes
        if radius: put(cct, 8 + 4 * 27, 'f', radius); put(root, 0x40 + 4 * 16, 'I', 1)  # a wider filter for colour; only with the weights of the full pass
        for k, at, top in ((limits, 339, 1023), (limits, 376, 255), (limits, 407, 255), (chroma, 438, 1023), (chroma, 467, 255), (chroma, 498, 255)):
            for i in range(17): o = 8 + 4 * (at + i); put(cct, o, 'f', min(struct.unpack_from('<f', cct, o)[0] * k, top))
        return bytes(root), bytes(cct)

    def anr(s, w, h, tuning, luma=0, limits=1, chroma=1, radius=0, passes=1):
        t = s.this; dims = s.put(words(w, h)); s.wr(t + 8, 1); assert not s.call(0x160ae8, t)
        root, cct = s.stronger(tuning, luma, limits, chroma, radius); s.oem(0x4664, 0x6830, 0x6824, cct[8:], root[0x40:0x3d0]); s.wr(t + 0x1530, 1)
        s.wr(t + 0x58, passes, 0, 10); s.wr(t + 0x90, dims, dims, t + 0x1534)      # 10 bit
        assert not s.call(0x161614, t, s.inp), 'ANR calculation failed'
        s.call(0x160bd0, t, s.inp); s.call(0x160d9c, t, s.inp)
        return [s.rec[9 * p:9 * p + 9] for p in range(passes)], [s.rd(s.iq + 0x180 + 0x38 * p, 14) for p in range(passes)]

    def tf(s, w, h, tuning, passes=1):
        t = s.this; s.wr(t + 8, 1); assert not s.call(0x1762a8, t); i = t + 0x28
        root, cct = tuning; s.oem(0x3388, 0x4520, 0x4518, cct[8:], root[0x58:0x198]); s.wr(t + 0x69c, 1)
        s.wr(i + 0x2c, w, h, passes); s.wr(i + 0x3c, 1, 5); s.wr(i + 0x48, fbits(1.0)); s.wr(i + 0x5c, s.iq + 0x994, s.iq + 0x260)
        assert not s.call(0x176d6c, t, s.inp), 'TF calculation failed'
        for k in range(passes): s.wr(s.iq + 0x180 + 0x38 * k, 1)
        s.call(0x17776c, t, s.inp); s.call(0x176394, t, s.inp)
        return [s.rec[k:k + 1] for k in range(passes)], [s.rd(s.iq + 0x260 + 0x158 * k, 86) for k in range(passes)]

    def asf(s, tuning, strength):
        f = list(struct.unpack('<1014f', tuning[1][:0xfd8]))
        for k in (218, 630):                                # gain of overshoot and undershoot, then their limits, two layers
            for j in range(k, k + 128): f[j] *= strength
        for j in (412, 413, 822, 823): f[j] *= strength ** 2        # the limits are the height of a halo
        t = s.this; i = t + 0x12c; o = s.alloc(0x1200); s.uc.mem_write(o + 4, struct.pack('<1014f', *f)); s.wr(o + 0xfdc, 1, 1, 0, 0)     # no skin tone, no colour edges
        s.uc.mem_write(o + 0xfec, tuning[0][0x50:0x78]); s.uc.mem_write(i + 0x59, b'\1' * 8)      # switches of the two layers are here
        s.wr(i + 0x70, 1)                                   # factor of the gain, whole numbers only
        s.wr(i + 0x28, fbits(1.0), fbits(1.0)); assert s.call(0x1862ac, i, o, s.put(words(t + 0x28, s.lut, t + 0x1a0))) in (0, 1)
        s.wr(t + 0x1d8, s.cmd); s.call(0x168e0c, t, s.inp); s.call(0x168c84, t, s.inp)
        return s.rec, s.rd(t + 0x1a0, 14)

    def ica(s, which):
        s.wr(s.this + 0x48, which); s.call(0x17215c, s.this, s.inp)
        return bytes(s.uc.mem_read(s.iq + 0xc0 * which, 0xc0))


# --------------------------------------------------------------------------- recipe

# words of the TF settings, 86 a pass; the firmware makes TF_CONFIG_0 and _1 out of the first ones
TF_WORDS = ('EN invalidMctfp disOutInd disUseInd disLumaGhost disChromaGhost smear anrDecY anrDecC enableLNR nEstL nEstC padRefl sadMode sadC5x3 '
            'lnrShY lnrShC isDCI indDominate fsRank fsLpf takeOof sameBlend fsFreeY fsFreeC oofConf blendMode enIndDec indDec invW dithY dithCb dithCr '
            'useAnroAsImg useImgAsMctfp erode dilate prng lnrH lnrV lnrSH lnrSV enTConf tConf').split() + [f'{n}{i}' for n in ('A1Y', 'A1C') for i in range(9)]

PAST4 = 125, 91, 144        # weights of the reduction of the past picture by 4, ds4to1v10_ipe of the tuning file, the same for all

def tf_alone(tuning, k):
    """the settings of small pass k for the full one: it looks for motion itself, while the full pass of the factory asks the small ones"""
    root, cct = map(bytearray, tuning); n, m = (len(cct) - 8) // 4, 80
    cct[12:8 + n] = cct[12 + k * n:8 + (k + 1) * n]; root[0x5c:0x58 + m] = root[0x5c + k * m:0x58 + (k + 1) * m]
    return bytes(root), bytes(cct)

def tf_range(rec, lo, hi):
    """the difference up to which a point stands still (node 8) and from which it moves (node 0), of 1023. The default settings have
    20 and 307, whatever tf_limits() says: there the limits are multiplied by 0 (bits 0-4 and 15-19) and these are added (5-14, 21-31, in halves)"""
    out = []
    for kind, reg, v in rec:
        v = list(v); at = (0x2f54 - reg) // 4; v[at:at + 9] = [int(lo * 2) << 5 | int(hi * 2) << 21] * 9; out.append((kind, reg, v))
    return out

def tf_light(rec, points, more, colour):
    """like tf_range(), but by light: points {light of 255: difference up to which a point stands still}, straight between them; from 31/16 of
    that + more it moves. The phone showed: a threshold is the limit * multiplier / 64 + what is added; the 17 limits lie 16 of 255 apart; of the light
    of now and of the past the lesser limit counts. The nine words are steps of something else and stay all alike"""
    xs = sorted(points); out = []
    def at(y):
        y = min(max(y, xs[0]), xs[-1]); i = max([j for j in range(len(xs) - 1) if xs[j] <= y] or [0])
        return points[xs[i]] + (points[xs[i + 1]] - points[xs[i]]) * (y - xs[i]) / (xs[i + 1] - xs[i]) if xs[1:] else points[xs[0]]
    L = [4 * round(at(16 * i)) | 4 * colour << 12 | 4 * colour << 22 for i in range(17)]
    for kind, reg, v in rec:
        v = list(v); a = (0x2eb4 - reg) // 4; v[a:a + 17] = L; v[a + 30:a + 32] = [0xffffffff, 0]      # no cap above, none below
        a = (0x2f54 - reg) // 4; v[a:a + 9] = [16 | 31 << 15 | int(2 * more) << 21] * 9; out.append((kind, reg, v))
    return out

def tf_limits(rec, limits):
    """what may differ from the past picture and still count as standing still: Y, U, V of 1023, one for all brightnesses"""
    out = []
    for kind, reg, v in rec:
        v = list(v); at = (0x2eb4 - reg) // 4
        one = limits[0] | limits[1] << 12 | limits[2] << 22
        v[at:at + 17] = [one] * 17; v[at + 30:at + 32] = [one] * 2; out.append((kind, reg, v))      # 2f2c, 2f30: not above, not below
    return out


class Recipe:
    def __init__(s): s.b = bytearray(); s.progs = []; s.tables = []
    def cdm(s, st, ty, rec):
        """captured writes -> CDM commands; tables are appended later, commands keep an index until then"""
        c = b''
        for x in rec:
            if x[0] == 'reg': c += words(3 << 24 | len(x[2]), x[1], *x[2])
            else: c += words(1 << 24 | (len(x[3]) - 1), len(s.tables), x[1] | x[2] << 24); s.tables.append(x[3])
        s.progs.append((st, ty, c))
    def build(s, cfgio, iq, strip, cdm):
        s.progs.sort(key=lambda p: p[0]); parts = [cfgio, iq, strip]; pos = HEADER; off = []
        for p in parts: off.append(pos); pos += len(p)
        lst = pos; pos += 16 * len(s.progs); tab = pos + sum(len(p[2]) for p in s.progs); at = []
        for t in s.tables: at.append(tab); tab += len(t)
        head, code = b'', b''
        for st, ty, c in s.progs:
            c = bytearray(c); i = 0
            while i < len(c):
                w = u32(c, i)
                if w >> 24 == 1: struct.pack_into('<I', c, i + 4, at[u32(c, i + 4)]); i += 12
                else: i += 8 + 4 * (w & 0xffff)
            head += words(st, ty, pos + len(code), len(c)); code += c
        out = words(MAGIC, VERSION, tab, off[0], off[1], off[2], len(strip), cdm, lst if s.progs else 0, len(s.progs))
        out += b''.join(parts) + head + code + b''.join(s.tables); assert len(out) == tab
        return out


def image(fmt, w, h): st = {P010: 2 * w, TP10: (w + 2) // 3 * 4}.get(fmt, w); st = (st + 63) & ~63; return words(fmt, w, h, *[0] * 10, st, h, st, h // 2, *[0] * 4)


def packed(w, h):
    """PD10, 8 bytes for 2 x 2 points, one plane: the only format of small past pictures; only the IPE itself reads them"""
    return words(PD10, w, h, *[0] * 10, (4 * w + 255) & ~255, h // 2, 0, 0, *[0] * 4)

def make(blob, w, h, anr=None, tf=None, asf=None, bands=0, out=None, sharp=.5, blend=.88, gain=16, ten=False, past=TP10, gamma=None, clean=(0, 1, 1, 0), passes=1, limits=None, words_tf=(), pyramid=False, span=None, light=None):
    """anr, tf, asf: Tuning.module(); bands: number of ICA matrices, 0 = no warp;
    gamma: curves of R, G, B after the cleaning; out: output size; the warp has to be on if its proportions are not those of the input"""
    assert not (tf and not anr), 'TF works only together with ANR in the same pass'
    ow, oh = out or (w, h); assert bands or w * oh == h * ow, 'other proportions need --ica'
    ports = [bytes(0x54)] * 14; ports[0] = image(P010 if ten else NV12, w, h); ports[8] = image(P010 if ten else NV12, ow, oh)
    if tf: ports[4] = ports[10] = image(past, w, h)
    d = w, h
    for k in range(1, passes):                              # the same picture 4, 16, 64 times smaller; sizes as the firmware counts them
        d = tuple((v + 7) // 4 & ~1 for v in d); ports[k] = image(NV12, *d)
    cfgio = b''.join(ports) + words(0, 0, 0, 0x20000, 0, 0, 0, 0); assert len(cfgio) == CFGIO
    iq = bytearray(IQ); put = lambda o, *v: struct.pack_into('<%dI' % len(v), iq, o, *v); r = Recipe()
    for i in (0, 1):                                        # interpolation tables, then windows = the whole frame
        iq[0xc0 * i:0xc0 * (i + 1)] = Lib(blob).ica(i); put(0xc0 * i, *(w, h, 0, 0, w, h) * 2); put(0xc0 * i + 0xb0, 0, 0)
        # The library's built-in cubic table is wrong: weights are halved in the register, but it has the middle one whole
        # (the picture doubles there), and one number has a wrong digit. The tuning files have it like this.
        struct.pack_into('<H', iq, 0xc0 * i + 0x4a, 0x3fc4)
        struct.pack_into('<16H', iq, 0xc0 * i + 0x68, *[v // 2 for v in struct.unpack_from('<16H', iq, 0xc0 * i + 0x68)])
    for o in (0x974, 0x984): put(o, 0, 1023, 0, 1023)       # output clamp
    if bands:
        put(0xb4, 1, 1, bands)                              # perspective on, columns, rows
        r.cdm(ICA1, T_ICA1, [('dmi', 0x1208, 1, ica_table([crop(w, h, ow, oh)] * bands, w, h, ow, oh))])
    if bands and tf:                                        # the same for the previous frame: from the result to where it was then
        put(0x174, 1, 1, bands); s = min(w / ow, h / oh); still = [s, 0, s / 2 - .5, 0, s, s / 2 - .5, 0, 0, 1]
        r.cdm(ICA2, T_ICA2, [('dmi', 0x1608, 1, ica_table([still] * bands, w, h, ow, oh))])
    if anr:
        for k, (rec, q) in enumerate(zip(*Lib(blob).anr(w, h, anr, *clean, passes))): r.cdm(ANR + k, T_ANR, rec); put(0x180 + 0x38 * k, 1, *q[1:])
    if tf and pyramid:                                      # as the factory: the small passes find what moves and tell the next one
        for k in range(1, passes): ports[4 + k] = ports[10 + k] = packed(*struct.unpack_from('<2I', ports[k], 4))
        cfgio = b''.join(ports) + cfgio[14 * 0x54:]
        for k, (rec, q) in enumerate(zip(*Lib(blob).tf(w, h, tf, passes))):
            r.cdm(TF + k, T_TF, rec); put(0x260 + 0x158 * k, 1, 0, *q[2:])
            put(0x26c + 0x158 * k, k == passes - 1)         # ask the smaller pass; the smallest has nobody to ask. The library leaves this off
            if k: put(0x7c8 + 20 * (k - 1), *PAST4)
        put(0x260 + 0x88, 0)
    elif tf:
        (rec,), (q,) = Lib(blob).tf(w, h, tf); r.cdm(TF, T_TF, tf_light(rec, *light) if light else tf_range(tf_limits(rec, limits) if limits else rec, *span or (20, 307)))
        put(0x260, 1, 0, 1, 1, *q[4:])                      # past picture valid, nothing told and nobody asked
        # The factory full pass hardly blends (6/256) and takes the frame itself for the previous one: the work is done in
        # the DS4 and DS16 passes, which we do not have. So: the real reference, and a share that grows with stillness.
        put(0x260 + 0x88, 0); put(0x260 + 0x58, 1)          # the same share for all frequencies: less noise left, no worse trails
        put(0x260 + 0x34, 0)                                # stillness is judged by 7x5 pixels, not by one, whose noise looks like motion
        put(0x260 + 0x54, 0)                                # what lies outside is asked of the reference's own warp: that of the frame calls the foot of a 4:3 frame outside
        # share of the past by stillness, node 8 "stands still", for gain 1, 2, 4 ... 32: what is left of the noise against the smear on moving things
        L = (0, 0, .57), (0, 0, .57), (0, 0, .89), (0, .44, .89), (.36, .89, 1), (1, 1, 1)
        C = (0, .44, .89), (0, .44, .89), (0, .44, .89), (0, .8, 1), (.53, 1, 1), (1, 1, 1)
        g = min(max(math.log2(max(gain, 1)), 0), 5); i = min(int(g), 4)
        for o, t, dark in ((0xb0, L, .67), (0xd4, C, .8)):
            c = [x + (g - i) * (y - x) for x, y in zip(t[i], t[i + 1])]; k = max(g - 4, 0)     # real noise beyond gain 16 looks like slight motion
            put(0x260 + o, *[round(256 * blend * x) for x in (0, 0, 0, 0, .27 * k, dark * k, *c)])
    for name, v in words_tf: k, name = (int(name[0]), name[2:]) if name[1] == '.' else (0, name); put(0x260 + 0x158 * k + 4 * TF_WORDS.index(name), v)
    if asf:
        rec, q = Lib(blob).asf(asf, sharp); put(0x890, *q)
        r.cdm(POSTLTM, T_GENERIC, [x for x in rec if x[0] == 'reg']); r.cdm(POSTLTM, T_ASF_LUT, [x for x in rec if x[0] == 'dmi'])
    if gamma:                                               # to RGB before the LTM, the curves and the way back after it
        put(0x818, 1); put(0x87c, 1); put(0x884, 1)
        r.cdm(PRELTM, T_GENERIC, [('reg', 0x5a68, cst_regs())]); r.cdm(POSTLTM, T_GENERIC, [('reg', 0x6468, ce_regs(LIFT if gamma[3:] else 1))])
        if gamma[3:]: put(0x888, 1); r.cdm(POSTLTM, T_GENERIC, [('reg', 0x6668, cs_regs(gamma[3]))])
        r.cdm(POSTLTM, T_GAMMA, [('dmi', 0x6008, k + 1, gamma_table(gamma[c])) for k, c in enumerate((1, 2, 0))])
    strip, cdm = Lib(blob).striping(cfgio, iq)
    return r.build(cfgio, bytes(iq), strip, cdm)


def test():
    val = lambda v: ((v & 0xffff) - ((v & 0x8000) << 1)) * 2.0 ** (((v >> 16 & 63) ^ 32) - 32 - 15)
    for x in (1, -1, .5, 1e-5, -3e-4, 8192, 65535.9, 2 ** 30, .99999): assert abs(val(ica_float(x)) - x) <= abs(x) * 2 ** -14, x
    assert ica_float(0) == 0 and val(ica_float(1e12)) > 2e9
    t = struct.unpack('<72I', ica_table([[2, 0, 0, 0, 2, 0, 0, 0, 2], [1, 0, 8, 0, 1, 6, 0, 0, 1]], 1920, 1080, 1920, 1080))
    assert [val(v) for v in t[:8]] == [1, 0, 0, 0, 1, 0, 0, 0] and abs(val(t[10]) - 8 * 8192 / 1920) < 1e-2 and not any(t[16:])
    c = [val(v) for v in struct.unpack('<8I', ica_table([crop(2304, 1728, 1920, 1080)], 2304, 1728, 1920, 1080)[:32])]
    assert abs(c[0] - 1) < 1e-4 and abs(c[4] - 1) < 1e-4 and abs(c[2]) < 2e-3 and abs(c[5] * 1728 / 6144 - 216) < 2e-2, c
    r = Recipe(); r.cdm(TF, T_TF, [('reg', 0x2e68, (1, 2))]); r.cdm(ICA1, T_ICA1, [('dmi', 0x1208, 1, ica_table([[1, 0, 0, 0, 1, 0, 0, 0, 1]], 64, 64, 64, 64))])
    iq = bytearray(IQ); struct.pack_into('<3I', iq, 0xb4, 1, 1, 1); im = image(NV12, 64, 64)
    b = r.build(im + bytes(7 * 0x54) + im + bytes(CFGIO - 9 * 0x54), bytes(iq), b'1234', 5)
    c = set_ica(b, [[1, 0, 2, 0, 1, 0, 0, 0, 1]]); d = [i for i in range(len(b)) if b[i] != c[i]]
    assert len(b) == len(c) == u32(b, 8) and d and len(b) - 288 <= d[0] and d[-1] < len(b) - 256
    t = struct.unpack('<256I', gamma_table([0, 1])); v = [w & 1023 for w in t]; d = [(w >> 10 ^ 512) - 512 for w in t]
    assert v == [4 * i for i in range(256)] and set(d) == {4}, 'nothing changes'
    t = struct.unpack('<256I', gamma_table([1, 0])); assert t[16] & 1023 == 940 and t[235] & 1023 == 64 and (t[100] >> 10 ^ 512) - 512 == -4
    assert cst_regs()[2::4] == [0, 512, 512] and sum(CE[:3]) == 256
    k = cs_regs([1, 1]); assert len(k) == 42 and k[8:16] == [683 | 683 << 16] * 8 and KNEES == sorted(KNEES) and len(KNEES) == 16
    r = Recipe(); r.cdm(POSTLTM, T_GAMMA, [('dmi', 0x6008, k, gamma_table([0, 1])) for k in (1, 2, 3)]); b = r.build(b'1234', b'1234', b'1234', 5)
    (_, _, v), = tf_light([('reg', 0x2e68, [7] * 94)], {40: 20, 80: 40}, 52, 30); assert v[19:36] == [4 * x | 120 << 12 | 120 << 22 for x in (20, 20, 20, 24, 32) + (40,) * 12] and v[59:68] == [16 | 31 << 15 | 104 << 21] * 9 and v[36] == 7 and v[49:51] == [0xffffffff, 0]
    c = set_gamma(b, [[0, 1], [0, .5], [.5, 1]]); at = gamma_at(c); assert [u32(c, a + 4 * 235) & 1023 for a in at] == [502, 940, 940] and [u32(c, a + 64) & 1023 for a in at] == [64, 502, 64]
    root = bytes(0x58) + b''.join(words(p, *[p * 100 + i for i in range(1, 20)]) for p in range(4)); cct = bytes(8) + b''.join(words(p, *[p * 1000 + i for i in range(1, 281)]) for p in range(4))
    a, c = tf_alone((root, cct), 2); assert len(a) == len(root) and len(c) == len(cct) and u32(a, 0x58) == 0 == u32(c, 8) and u32(a, 0x5c) == 201 and u32(c, 12) == 2001 and u32(c, 8 + 4 * 280) == 2280 and c[8 + 4 * 281:] == cct[8 + 4 * 281:]
    print('ok')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--lib'); p.add_argument('--tuning'); p.add_argument('--gain', type=float, default=1.0, help='sensor gain the tuning is taken for')
    p.add_argument('--size', default='1920x1080'); p.add_argument('--out-size', help='the same as --size if not given')
    p.add_argument('--ten', action='store_true', help='ten bits in and out, P010')
    p.add_argument('--past', default='tp10', choices=('p010', 'tp10', 'nv12'), help='how the past picture is kept')
    p.add_argument('--anr', action='store_true')
    p.add_argument('--tf', type=float, nargs='?', const=.88, default=0, metavar='SHARE', help='largest share of the previous frame, up to 0.99')
    p.add_argument('--luma', type=int, default=0, metavar='RADIUS', help='clean light in space too, radius 1..4; the factory: 0')
    p.add_argument('--luma-limits', type=float, default=1, metavar='K', help='times the factory difference of neighbours that are averaged')
    p.add_argument('--chroma-limits', type=float, default=1, metavar='K')
    p.add_argument('--chroma', type=int, default=0, metavar='RADIUS', help='a test: a wider filter for colour, 1..4')
    p.add_argument('--passes', type=int, default=1, choices=(1, 2, 3, 4), help='clean in small pictures too, which the driver has to be given')
    p.add_argument('--tf-mode', default='default', choices=('default', 'video1', 'video2', 'pyramid'), help='settings of the filter in time: the '
                   'default ones; those of the factory video, of small pass 1 or 2 in the full pass; of all --passes')
    p.add_argument('--tf-limits', type=int, nargs=3, metavar=('Y', 'U', 'V'), help='a difference that still counts as noise, of 1023')
    p.add_argument('--tf-range', type=float, nargs=2, metavar=('STILL', 'MOVES'), help='difference up to which a point stands still and from which it moves, of 1023; the factory: 20 307')
    p.add_argument('--tf-light', nargs='+', metavar='LIGHT=STILL', help='instead of --tf-range: STILL of 1023 by light of 255, and more=N: a point moves from 31/16 STILL + N on, colour=N: STILL for colour')
    p.add_argument('--tf-set', nargs='*', default=[], metavar='WORD=N', help='words of TF_WORDS for tests; 1.WORD: of pass 1')
    p.add_argument('--asf', type=float, nargs='?', const=.4, default=0, metavar='STRENGTH', help='sharpening, 1 = as the factory')
    p.add_argument('--ica', type=int, nargs='?', const=1, default=0, metavar='BANDS', help='enable the warp with 1..9 matrices')
    p.add_argument('--gamma', nargs='?', const='', metavar='FILE', help='curves after the cleaning, see gamma_curves(); no file: they change nothing')
    p.add_argument('--set-gamma', nargs=2, metavar=('RECIPE', 'FILE'), help='put other curves into a recipe made with --gamma')
    p.add_argument('--set-ica', nargs='+', metavar=('RECIPE', 'M'), help='put 9 numbers per band into a recipe, output -> input, pixels')
    p.add_argument('-o'); p.add_argument('--test', action='store_true'); a = p.parse_args()
    if a.test: return test()
    if a.set_gamma: out = set_gamma(open(a.set_gamma[0], 'rb').read(), gamma_curves(a.set_gamma[1])); a.o = a.o or a.set_gamma[0]
    elif a.set_ica:
        m = [float(x) for x in a.set_ica[1:]]; assert m and len(m) % 9 == 0, 'nine numbers per matrix'
        out = set_ica(open(a.set_ica[0], 'rb').read(), [m[i:i + 9] for i in range(0, len(m), 9)]); a.o = a.o or a.set_ica[0]
    else:
        if not a.lib or not a.o: p.error('--lib and -o are needed')
        blob = open(a.lib, 'rb').read(); w, h = map(int, a.size.split('x'))
        if hashlib.sha256(blob).hexdigest() != LIB_SHA: sys.exit('another build of camera.qcom.so: function addresses will not match')
        if not 0 <= a.ica <= 9: p.error('1..9 matrices')
        if not (0 <= a.luma <= 4 and 0 <= a.chroma <= 4): p.error('--luma, --chroma 0..4')
        if a.tf_range and (not 0 <= a.tf_range[0] < a.tf_range[1] < 1024 or a.tf_range[0] >= 512): p.error('--tf-range')
        light = None
        if a.tf_light:
            d = {k: float(v) for k, v in (x.split('=') for x in a.tf_light)}; more = d.pop('more', 52); colour = int(d.pop('colour', 30)); light = {int(k): v for k, v in d.items()}, more, colour
            if not light[0] or not all(0 <= v < 512 for v in (more, *light[0].values())) or not 0 <= colour < 256 or a.tf_range or a.tf_limits: p.error('--tf-light')
        if not 0 <= a.tf < 1: p.error('--tf below 1')
        if (a.anr or a.tf or a.asf) and not a.tuning: p.error('--tuning is needed')
        t = Tuning(a.tuning) if a.tuning else None; mod = lambda on, n: t.module(n, a.gain) if on else None
        mtf = t.module('tf10_ipe', a.gain, a.tf_mode != 'default') if a.tf else None
        if a.tf_mode in ('video1', 'video2'):               # and blend in time, decide by what ANR has cleaned, as the default settings do
            mtf = tf_alone(mtf, int(a.tf_mode[-1])); a.tf_set = ['blendMode=0', 'useAnroAsImg=1', 'anrDecY=1', 'anrDecC=1', 'fsFreeY=3', 'fsFreeC=3'] + a.tf_set
        out = make(blob, w, h, mod(a.anr or a.tf, 'anr10_ipe'), mtf, mod(a.asf, 'asf30_ipe'), a.ica, tuple(map(int, a.out_size.split('x'))) if a.out_size else None, a.asf, a.tf, a.gain, a.ten, {'p010': P010, 'tp10': TP10, 'nv12': NV12}[a.past], None if a.gamma is None else gamma_curves(a.gamma), (a.luma, a.luma_limits, a.chroma_limits, a.chroma), a.passes, a.tf_limits, [(x.split('=')[0], int(x.split('=')[1])) for x in a.tf_set], a.tf_mode == 'pyramid', a.tf_range, light)
    open(a.o, 'wb').write(out); print('%s: %d bytes, %d programs' % (a.o, len(out), u32(out, 36)))


if __name__ == '__main__': main()
