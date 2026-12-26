#!/usr/bin/env python3
"""Проверка патчей 0004-0009. Сам поток пускает v4l2-ctl; здесь события и настройки. Порядок: README.md.

  camtest.py selftest                       разбор и подстройка без телефона
  camtest.py sof CSID [N]                   начала кадров: номер, время, промежуток
  camtest.py bracket CSID SENSOR E:A:D ...  новая тройка выдержка:аналог:цифра на каждый кадр
  camtest.py embedded FILE [HEX ...]        регистры из встроенных данных (DT 0x12)
  camtest.py pdaf FILE                      сетка фаз 16x12 (DT 0x36)
  camtest.py ois SENSOR [СЕКУНД]            гироскоп и линза стабилизатора, CSV
  camtest.py sync CSID0 CSID1 SENSOR1       вторая камера подстраивается под первую
  camtest.py flash CSID SENSOR LED [мкА]    вспышка между кадрами (/sys/class/leds/LED)

CSID, SENSOR: /dev/v4l-subdevN, номер даёт media-ctl -e 'msm_csid0'."""
import array, ctypes, fcntl, os, select, struct, sys, time

VBLANK, HBLANK, PIXRATE = 0x009e0901, 0x009e0902, 0x009f0902
EXPOSURE, AGAIN, DGAIN = 0x00980911, 0x009e0903, 0x009f0905
OIS_STATE = 0x00980900 + 0x1f01


def ioc(d, nr, size):
    return d << 30 | size << 16 | ord('V') << 8 | nr


def ctrls(fd, nr, items):
    """items: (id, size, value); size 0 is a plain 32-bit value. Applied together."""
    buf = array.array('B', b''.join(struct.pack('<IIIq', i, s, 0, v) for i, s, v in items))
    head = array.array('B', struct.pack('<IIIiIxxxxQ', 0, len(items), 0, 0, 0, buf.buffer_info()[0]))
    fcntl.ioctl(fd, ioc(3, nr, 32), head)
    return [struct.unpack_from('<q', buf, 20 * n + 12)[0] for n in range(len(items))]


def put(fd, **kw):
    ids = dict(vblank=VBLANK, exposure=EXPOSURE, again=AGAIN, dgain=DGAIN)
    ctrls(fd, 72, [(ids[k], 0, v) for k, v in kw.items()])


def get(fd, cid, size=0):
    v = ctrls(fd, 71, [(cid, size, 0)])[0]
    return v if size else v & 0xffffffff


def limits(fd, cid):
    q = array.array('B', struct.pack('<I', cid) + bytes(64))
    fcntl.ioctl(fd, ioc(3, 36, 68), q)
    return struct.unpack_from('<ii', q, 40)


class Sof:
    """V4L2_EVENT_FRAME_SYNC of one CSID"""
    def __init__(self, path):
        self.fd = os.open(path, os.O_RDWR)
        fcntl.ioctl(self.fd, ioc(1, 90, 32), struct.pack('<8I', 4, 0, 0, 0, 0, 0, 0, 0))

    def next(self):
        p = select.poll()
        p.register(self.fd, select.POLLPRI)
        if not p.poll(3000):
            sys.exit('нет начал кадров 3 с: поток не идёт или нет патча 0004')
        ev = array.array('B', bytes(136))
        fcntl.ioctl(self.fd, ioc(2, 89, 136), ev)
        return struct.unpack_from('<I', ev, 8)[0], struct.unpack_from('<qq', ev, 80)

    def __iter__(self):
        while True:
            seq, (s, ns) = self.next()
            yield seq, s + ns / 1e9


def size(path):
    """active format of pad 0"""
    b = array.array('B', struct.pack('<II', 1, 0) + bytes(80))
    with open(path, 'rb+', buffering=0) as f:
        fcntl.ioctl(f, ioc(3, 4, 88), b)
    return struct.unpack_from('<II', b, 8)


def embedded(data):
    """CCS embedded data, simplified 2-byte tagged: {register: value}"""
    # RAW10 packing: every fifth byte is a filler
    if len(data) > 9 and data[4] == data[9] == 0x55:
        data = bytes(b for n, b in enumerate(data) if n % 5 != 4)
    if not data or data[0] != 0x0a:
        raise ValueError('не встроенные данные: первый байт не 0x0A')
    regs, addr = {}, 0
    for tag, val in zip(data[1::2], data[2::2]):
        if tag == 0xaa:
            addr = val << 8 | addr & 0xff
        elif tag == 0xa5:
            addr = addr & 0xff00 | val
        elif tag == 0x5a:
            regs[addr] = val
            addr += 1
        elif tag == 0x55:
            addr += 1
        elif tag == 0x07:
            break
        else:
            raise ValueError(f'метка 0x{tag:02x}')
    return regs


def pdaf(data):
    """12 rows of 16 (confidence, phase). The layout is as libcamera describes it.
    A cell without a measurement is None: 00 10 00 ff, or a filler 55 55 55 55."""
    # The header is 01 15 55 55 55 in 2328x1746
    if len(data) < 194 * 5 or data[5:9] != b'\x55' * 4:
        raise ValueError('не статистика фаз')
    cells = []
    for n in range(192):
        e = bytes(data[(n + 2) * 5:(n + 2) * 5 + 4])
        if e in (b'\x55' * 4, b'\0\x10\0\xff'):
            cells.append(None)
            continue
        a, b, c = e[:3]
        cells.append((a << 3 | b >> 5, ((b & 0x0f) - (b & 0x10)) * 64 + (c >> 2)))
    return [cells[r * 16:r * 16 + 16] for r in range(12)]


SPREAD = 8      # frames over which a correction is spread


def align(late, period, line, room):
    """Lines to add to each of SPREAD frames of a camera which is `late` seconds
    behind. It can hardly be sped up (`room` lines a frame), so it is mostly
    slowed down until it meets the next frame of the other one."""
    late %= period
    if late / line <= room * SPREAD:
        return -round(late / line / SPREAD)
    return round((period - late) / line / SPREAD)


def cmd_sof(csid, n=60):
    awake()
    prev = None
    for i, (seq, t) in enumerate(Sof(csid)):
        print(seq, f'{t:.6f}', f'{(t - prev) * 1e3:.3f} мс' if prev else '')
        prev = t
        if i >= int(n):
            break


def cmd_bracket(csid, sensor, *steps):
    steps = [tuple(int(x, 0) for x in s.split(':')) for s in steps]
    fd = os.open(sensor, os.O_RDWR)
    for seq, t in Sof(csid):
        e, a, d = steps[seq % len(steps)]
        put(fd, exposure=e, again=a, dgain=d)
        late = time.clock_gettime(time.CLOCK_MONOTONIC) - t
        print(f'кадр {seq}: послано {e}:{a}:{d} для кадра {seq + 2}, через {late * 1e3:.2f} мс от начала')


def cmd_embedded(path, *regs):
    r = embedded(open(path, 'rb').read())
    if regs:
        print(*(f'{x}={r.get(int(x, 16), -1):#04x}' for x in regs))
    else:
        for a in sorted(r):
            print(f'{a:04x} {r[a]:02x}')
    print(f'выдержка {r.get(0x202, 0) << 8 | r.get(0x203, 0)}, аналог {r.get(0x204, 0) << 8 | r.get(0x205, 0)}')


def cmd_pdaf(path):
    for row in pdaf(open(path, 'rb').read()):
        print(' '.join(f'{x[1]:5d}/{x[0]:<4d}' if x else '    -     ' for x in row))


def cmd_ois(sensor, seconds=5):
    fd = os.open(sensor, os.O_RDWR)
    out = (ctypes.c_int64 * 7)()
    end = time.monotonic() + float(seconds)
    print('ns,g0,g1,g2,g3,lens_x,lens_y')
    while time.monotonic() < end:
        ctrls(fd, 71, [(OIS_STATE, 56, ctypes.addressof(out))])
        print(*out, sep=',')


def awake():
    """FRAME_SYNC and buffer times are taken in the interrupt: a sleeping CPU answers up to 2.6 ms late. Held awake: 0.01 ms."""
    try:
        f = os.open('/dev/cpu_dma_latency', os.O_WRONLY)
        os.write(f, struct.pack('i', 50))
        return f            # in force while it is open
    except OSError:
        print('нет прав на /dev/cpu_dma_latency: метки времени гуляют до 2,6 мс, запустите от root', file=sys.stderr)


def cmd_sync(csid0, csid1, sensor1):
    awake()
    a, b = Sof(csid0), Sof(csid1)
    fd = os.open(sensor1, os.O_RDWR)
    w, h = size(sensor1)
    line = (get(fd, HBLANK) + w) / get(fd, PIXRATE, 8)
    low = limits(fd, VBLANK)[0]
    times = [[], []]

    def collect(n):
        times[0].clear(), times[1].clear()
        while min(map(len, times)) < n:
            p = select.poll()
            p.register(a.fd, select.POLLPRI), p.register(b.fd, select.POLLPRI)
            for f, _ in p.poll(3000) or sys.exit('нет начал кадров 3 с'):
                k = f == b.fd
                _, (s, ns) = (a, b)[k].next()
                times[k].append(s + ns / 1e9)
    while True:
        collect(5)
        period = (times[0][-1] - times[0][0]) / (len(times[0]) - 1)
        base = max(low, round(period / line) - h)
        late = (times[1][-1] - times[0][-1]) % period
        near = min(late, period - late) < 150e-6    # good enough: a line too many would cost a whole period
        extra = 0 if near else align(late, period, line, base - low)
        print(f'период {period * 1e3:.3f} мс, вторая {(late if late < period / 2 else late - period) * 1e3:+.3f} мс, поправка {extra} строк')
        put(fd, vblank=base + extra)
        collect(SPREAD)
        put(fd, vblank=base)
        collect(4)          # the last VBLANK is in force after 3 frames


def cmd_flash(csid, sensor, led, ua=500000):
    fd = os.open(sensor, os.O_RDWR)
    w, h = size(sensor)
    line = (get(fd, HBLANK) + w) / get(fd, PIXRATE, 8)
    dark = get(fd, VBLANK) * line
    pulse = dark - 0.004
    if pulse < 0.005:
        sys.exit(f'между кадрами {dark * 1e3:.1f} мс, мало: увеличьте vertical_blanking')
    put(fd, exposure=limits(fd, EXPOSURE)[1])
    d = f'/sys/class/leds/{led}/'
    for f, v in ('flash_brightness', int(ua)), ('flash_timeout', min(int(pulse * 1e6), 300000)):
        open(d + f, 'w').write(str(v))
    with open(d + 'flash_strobe', 'w') as strobe:
        for n, (seq, t) in enumerate(Sof(csid)):
            if n < 4:       # the exposure is in force after 2 frames
                continue
            # every line of the next frame is being exposed after this one is read
            time.sleep(max(0, t + h * line + 0.001 - time.clock_gettime(time.CLOCK_MONOTONIC)))
            strobe.write('1')
            strobe.flush()
            print(f'вспышка {min(pulse, 0.3) * 1e3:.0f} мс, освещён кадр {seq + 1}')
            return


def cmd_selftest():
    # phase statistics: write cells and read them back
    want = [((n * 37) % 2048, (n * 53) % 2048 - 1024) for n in range(192)]
    want[5] = None
    raw = bytearray(b'\x01\x15' + b'\x55' * 8)
    for x in want:
        c, p = x or (0, -1024)
        raw += bytes([c >> 3, (c & 7) << 5 | (p >> 6) & 0x1f, (p & 0x3f) << 2, 0 if x else 0xff, 0x55])
    assert sum(pdaf(bytes(raw)), []) == want

    # embedded data, with and without the fillers of RAW10
    plain = bytes([0x0a, 0xaa, 0x02, 0xa5, 0x02, 0x5a, 0x12, 0x5a, 0x34, 0x55, 0, 0x5a, 0x77, 0x07, 0x07, 0x07])
    packed = b''.join(plain[i:i + 4] + b'\x55' for i in range(0, 16, 4))
    for d in plain, packed:
        assert embedded(d) == {0x202: 0x12, 0x203: 0x34, 0x205: 0x77}

    # alignment: IMX376 against 30 fps, from any phase; VBLANK acts 3 frames later
    line, low, period = 5624 / 800e6, 4736, 1 / 30
    base = round(period / line)
    for start in range(0, 33, 4):
        t, m, queue = start / 1e3, 0.0, [base] * 3
        for _ in range(12):
            extra = align(t - m, period, line, base - low)
            for n in [base + extra] * SPREAD + [base] * 9:
                queue.append(n)
                assert n >= low
                t, m = t + queue.pop(0) * line, m + period
        err = (t - m + period / 2) % period - period / 2
        assert abs(err) < 100e-6, (start, err)
    assert ctypes.sizeof(ctypes.c_int64 * 7) == 56
    print('ok')


if __name__ == '__main__':
    f = globals().get('cmd_' + (sys.argv[1] if len(sys.argv) > 1 else ''))
    if not f:
        sys.exit(__doc__)
    try:
        f(*sys.argv[2:])
    except KeyboardInterrupt:
        pass
