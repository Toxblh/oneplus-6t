#!/usr/bin/env python3
"""Builds an IPE frame recipe (icp-ipe.h) for the SDM845.

The striping library and the maths that turns factory tuning into registers live in the phone's own
camera.qcom.so, which is closed and is NOT part of this repository. Take it and the tuning files from
your phone; this script runs a few of its functions in an emulator. Do not publish what it writes.

  ipe_recipe.py --lib camera.qcom.so --size 1920x1080 -o plain.bin
  ipe_recipe.py --lib camera.qcom.so --tuning com.qti.tuned.semco_imx519.bin --gain 4 \\
                --anr --tf --asf --ica -o full.bin
  ipe_recipe.py --set-ica full.bin 1 0 8  0 1 0  0 0 1     # a new matrix, no library needed
  ipe_recipe.py --test

Needs python3-unicorn and python3-pyelftools (not for --set-ica).
"""
import argparse, hashlib, math, struct, sys

LIB_SHA = '9b4ef981c6d19ffccdf3a100f1201eca029320417bb8ae34f6314d5cd4214292'   # OxygenOS 11.1.2.2, 32 bit
MAGIC, VERSION, HEADER = 0x52455049, 1, 40
CFGIO, IQ = 0x4b8, 0xa04
NV12, P010, TP10 = 20, 19, 18
# enum ipe_prog_set, program types of the firmware
POSTLTM, ANR, TF, ICA1, ICA2 = 1, 2, 6, 10, 11
T_ICA1, T_ICA2, T_ASF_LUT, T_ANR, T_TF, T_GENERIC = 9, 10, 14, 18, 19, 20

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
    def module(s, name, gain):
        """default mode of a module -> (its fixed part, the region tuned for the sensor gain nearest to `gain`)"""
        root = s.data(next(i for i in s.order if s.sym[i][0] == name)); d = root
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

    def anr(s, w, h, tuning):
        t = s.this; dims = s.put(words(w, h)); s.wr(t + 8, 1); assert not s.call(0x160ae8, t)
        root, cct = tuning; s.oem(0x4664, 0x6830, 0x6824, cct[8:], root[0x40:0x3d0]); s.wr(t + 0x1530, 1)
        s.wr(t + 0x58, 1, 0, 10); s.wr(t + 0x90, dims, dims, t + 0x1534)      # one pass, 10 bit
        assert not s.call(0x161614, t, s.inp), 'ANR calculation failed'
        s.call(0x160bd0, t, s.inp); s.call(0x160d9c, t, s.inp)
        return s.rec[:9], s.rd(s.iq + 0x180, 14)

    def tf(s, w, h, tuning):
        t = s.this; s.wr(t + 8, 1); assert not s.call(0x1762a8, t); i = t + 0x28
        root, cct = tuning; s.oem(0x3388, 0x4520, 0x4518, cct[8:], root[0x58:0x198]); s.wr(t + 0x69c, 1)
        s.wr(i + 0x2c, w, h, 1); s.wr(i + 0x3c, 1, 5); s.wr(i + 0x48, fbits(1.0)); s.wr(i + 0x5c, s.iq + 0x994, s.iq + 0x260)
        assert not s.call(0x176d6c, t, s.inp), 'TF calculation failed'
        s.wr(s.iq + 0x180, 1); s.call(0x17776c, t, s.inp); s.call(0x176394, t, s.inp)
        return s.rec[:1], s.rd(s.iq + 0x260, 86)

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


def make(blob, w, h, anr=None, tf=None, asf=None, bands=0, out=None, sharp=.5, blend=.88, gain=16, ten=False, past=TP10):
    """anr, tf, asf: Tuning.module(); bands: number of ICA matrices, 0 = no warp;
    out: output size; the warp has to be on if its proportions are not those of the input"""
    assert not (tf and not anr), 'TF works only together with ANR in the same pass'
    ow, oh = out or (w, h); assert bands or w * oh == h * ow, 'other proportions need --ica'
    ports = [bytes(0x54)] * 14; ports[0] = image(P010 if ten else NV12, w, h); ports[8] = image(P010 if ten else NV12, ow, oh)
    if tf: ports[4] = ports[10] = image(past, w, h)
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
    if anr: rec, q = Lib(blob).anr(w, h, anr); r.cdm(ANR, T_ANR, rec); put(0x180, 1, *q[1:])
    if tf: rec, q = Lib(blob).tf(w, h, tf); r.cdm(TF, T_TF, rec); put(0x260, 1, *q[1:])
    if tf:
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
    if asf:
        rec, q = Lib(blob).asf(asf, sharp); put(0x890, *q)
        r.cdm(POSTLTM, T_GENERIC, [x for x in rec if x[0] == 'reg']); r.cdm(POSTLTM, T_ASF_LUT, [x for x in rec if x[0] == 'dmi'])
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
    print('ok')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--lib'); p.add_argument('--tuning'); p.add_argument('--gain', type=float, default=1.0, help='sensor gain the tuning is taken for')
    p.add_argument('--size', default='1920x1080'); p.add_argument('--out-size', help='the same as --size if not given')
    p.add_argument('--ten', action='store_true', help='ten bits in and out, P010')
    p.add_argument('--past', default='tp10', choices=('p010', 'tp10', 'nv12'), help='how the past picture is kept')
    p.add_argument('--anr', action='store_true')
    p.add_argument('--tf', type=float, nargs='?', const=.88, default=0, metavar='SHARE', help='largest share of the previous frame, up to 0.99')
    p.add_argument('--asf', type=float, nargs='?', const=.4, default=0, metavar='STRENGTH', help='sharpening, 1 = as the factory')
    p.add_argument('--ica', type=int, nargs='?', const=1, default=0, metavar='BANDS', help='enable the warp with 1..9 matrices')
    p.add_argument('--set-ica', nargs='+', metavar=('RECIPE', 'M'), help='put 9 numbers per band into a recipe, output -> input, pixels')
    p.add_argument('-o'); p.add_argument('--test', action='store_true'); a = p.parse_args()
    if a.test: return test()
    if a.set_ica:
        m = [float(x) for x in a.set_ica[1:]]; assert m and len(m) % 9 == 0, 'nine numbers per matrix'
        out = set_ica(open(a.set_ica[0], 'rb').read(), [m[i:i + 9] for i in range(0, len(m), 9)]); a.o = a.o or a.set_ica[0]
    else:
        if not a.lib or not a.o: p.error('--lib and -o are needed')
        blob = open(a.lib, 'rb').read(); w, h = map(int, a.size.split('x'))
        if hashlib.sha256(blob).hexdigest() != LIB_SHA: sys.exit('another build of camera.qcom.so: function addresses will not match')
        if not 0 <= a.ica <= 9: p.error('1..9 matrices')
        if not 0 <= a.tf < 1: p.error('--tf below 1')
        if (a.anr or a.tf or a.asf) and not a.tuning: p.error('--tuning is needed')
        t = Tuning(a.tuning) if a.tuning else None; mod = lambda on, n: t.module(n, a.gain) if on else None
        out = make(blob, w, h, mod(a.anr or a.tf, 'anr10_ipe'), mod(a.tf, 'tf10_ipe'), mod(a.asf, 'asf30_ipe'), a.ica, tuple(map(int, a.out_size.split('x'))) if a.out_size else None, a.asf, a.tf, a.gain, a.ten, {'p010': P010, 'tp10': TP10, 'nv12': NV12}[a.past])
    open(a.o, 'wb').write(out); print('%s: %d bytes, %d programs' % (a.o, len(out), u32(out, 36)))


if __name__ == '__main__': main()
