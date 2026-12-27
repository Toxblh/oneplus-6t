#!/usr/bin/python3
"""На телефоне, от root, камера закрыта: движение картинки, гироскоп телефона и линза OIS одной записью.

camera-shake.py КАТАЛОГ [СЪЁМОК]   ждёт кнопку громкости, снимает 2 x 60 с: OIS включён, потом выключен
Вибрация: старт, каждая смена движения, в конце длинная. Нужны camera-ppp/film рядом с FILM, see.py и camtest.py."""
import ctypes, fcntl, os, select, struct, subprocess, sys, threading, time
sys.path[:0] = ['/usr/local/lib/motiond', os.path.dirname(os.path.abspath(__file__))]
import see, camtest
FILM = os.environ.get('FILM', '/home/toxblh/git/cam-w/film'); SENSOR = '/dev/v4l-subdev21'
KEYS = '/dev/input/event3'; STEPS = [6, 12, 12, 10, 10, 10]    # покой, кивки, повороты, крен, проводка, шаги
if os.environ.get('SHORT'): STEPS = [1] * 6
OIS_ON = 0x009a0916
USER = ['runuser', '-u', 'toxblh', '--', 'env', 'XDG_RUNTIME_DIR=/run/user/1000', 'WAYLAND_DISPLAY=wayland-0', 'DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus']


def buzz(n, ms=350):
    """Мотором напрямую: тихий режим телефона обычную вибрацию глушит."""
    dev = next(f'/dev/input/{e}' for e in os.listdir('/sys/class/input') if e.startswith('event') and 'haptics' in open(f'/sys/class/input/{e}/device/name').read())
    fd = os.open(dev, os.O_RDWR); effect = bytearray(struct.pack('<HhHHHHHxxHH', 0x50, -1, 0, 0, 0, ms, 0, 0xffff, 0xffff).ljust(48, b'\0'))
    fcntl.ioctl(fd, 0x40304580, effect, True); num = struct.unpack_from('<h', effect, 2)[0]    # EVIOCSFF, FF_RUMBLE
    for _ in range(n): os.write(fd, struct.pack('qqHHi', 0, 0, 0x15, num, 1)); time.sleep(ms / 1000 + .2)
    os.close(fd)


SAY = ['1. Держи ровно', '2. Кивай: от себя и к себе', '3. Поворачивай влево-вправо', '4. Крени, как руль', '5. Плавно веди в сторону и обратно', '6. Иди']


def say(text, more=''):
    subprocess.Popen(['timeout', '3', *USER, 'notify-send', '-u', 'critical', '-a', 'Камера', '-h', 'string:x-canonical-private-synchronous:shake', '-r', '7719', text, more], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wait_key():
    fd = os.open(KEYS, os.O_RDONLY)
    while True:
        _, _, kind, _, value = struct.unpack('qqHHi', os.read(fd, 24))
        if kind == 1 and value == 1: os.close(fd); return


def gyro(path, stop):
    s = see.See(); u = s.lookup(['gyro'])['gyro'][0]; s.request(u, 513, b'\x0d' + struct.pack('<f', 416))
    with open(path, 'w') as f:
        while not stop.is_set():
            for _, mid, ts, p in s.recv(.2) or []:
                if mid == 1025 and p: print('%.6f' % (ts / 19.2e6), '%.6f' % time.monotonic(), *see.floats(see.parse(p)), sep=',', file=f)


def lens(path, stop):
    fd = os.open(SENSOR, os.O_RDWR); out = (ctypes.c_int64 * 7)()
    with open(path, 'w') as f:
        while not stop.is_set():
            a = time.monotonic_ns(); camtest.ctrls(fd, 71, [(camtest.OIS_STATE, 56, ctypes.addressof(out))]); print(a, time.monotonic_ns(), *out, sep=',', file=f); time.sleep(.002)


def take(d, name, ois):
    total = sum(STEPS)
    p = subprocess.Popen([*USER, f'PPP_TRACE={d}/{name}.jsonl', 'TAP=.5,.5,0', 'LOCK=1', FILM, f'{d}/{name}.mp4', str(total + 3), '0', '0'], stdout=open(f'{d}/{name}.log', 'w'), stderr=subprocess.STDOUT, cwd=os.path.dirname(FILM))
    time.sleep(5)
    if p.poll() is not None: print('камера занята, закройте приложение'); time.sleep(3); return take(d, name, ois)
    fd = os.open(SENSOR, os.O_RDWR); camtest.ctrls(fd, 72, [(OIS_ON, 0, ois)])
    stop = threading.Event(); T = threading.Thread(target=lens, args=(f'{d}/{name}.ois', stop)); T.start()
    with open(f'{d}/{name}.steps', 'w') as f:
        for i, s in enumerate(STEPS): print(time.monotonic(), i, file=f, flush=True); say(SAY[i], f'{s} с, проход {2 - ois} из 2'); buzz(1); time.sleep(s - .55)
    stop.set(); T.join(); p.wait(20); camtest.ctrls(fd, 72, [(OIS_ON, 0, 1)]); os.close(fd)


def main(d, n=2):
    os.makedirs(d, exist_ok=True); os.chmod(d, 0o777); awake = camtest.awake()
    if not os.environ.get('NOW'): say('Нажми громкость вверх', 'начнём через 8 с'); wait_key(); say('Приготовься', 'начало через 8 с')
    stop = threading.Event(); G = threading.Thread(target=gyro, args=(f'{d}/gyro', stop)); G.start(); time.sleep(2)
    for i in range(int(n)): take(d, ('on', 'off')[i % 2], 1 - i % 2); say('Проход окончен' if not i else 'Считаю', 'второй через 10 с, всё то же' if not i else ''); buzz(3); time.sleep(3)
    stop.set(); G.join(); say('Готово, спасибо'); buzz(1, 1500); print('готово')


if __name__ == '__main__': main(*sys.argv[1:])
