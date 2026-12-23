"""Bounded QMI LOC tracking profiles. No persistent service or location logs."""
import argparse
from contextlib import ExitStack
import fcntl
import os
from pathlib import Path
import signal
import socket
import struct
import subprocess
import sys
import time

from assist_time import send_utc
from diagnose import measurements
from gnss import Loc, number, tlv, unpack

SESSION = 57


def show(message):
    print(message, flush=True)


def initial_position(line):
    if not line.strip():
        return b''
    try:
        lat, lon = map(float, line.split())
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError()
    except ValueError:
        raise ValueError('Введите широту и долготу через пробел, например 51.5 -0.1') from None
    return tlv(16, 'd', lat) + tlv(17, 'd', lon) + tlv(18, 'f', 30000.) + tlv(19, 'B', 68)


def xtra(loc):
    try:
        start, hours = struct.unpack('<QH', loc.call(0x37)[16])
        return 'действуют' if start <= time.time() < start+hours*3600 else 'просрочены'
    except (TimeoutError, RuntimeError, KeyError, struct.error):
        return 'нет данных'


def set_checked(loc, query, request, value):
    if query == 0x4b:
        loc.call(request, tlv(1, 'I', value))
        current = number(loc.call(query)[16])
    else:
        loc.call(request, tlv(18, 'I', value))
        current = number(loc.call(query, tlv(1, 'Q', 4))[18])
    if current != value:
        raise RuntimeError(f'Не подтверждена настройка {query:#x}, ожидалось {value}, получено {current}')


def restore(loc, query, request, old):
    for attempt in range(5):
        try:
            set_checked(loc, query, request, old)
            return
        except (RuntimeError,TimeoutError):
            if attempt == 4:
                raise
            time.sleep(1)


def switch(loc, stack, query, request, old, new):
    if old != new:
        stack.callback(restore, loc, query, request, old)
        set_checked(loc, query, request, new)


def start_request():
    return tlv(1, 'B', SESSION) + b''.join(tlv(k, 'I', v) for k, v in
        [(16, 1), (17, 3), (18, 2), (19, 1000), (21, 2), (22, 1000)])


def mm_properties(*options):
    text = subprocess.check_output(['mmcli',*options,'-K'], text=True, timeout=5,
                                   env={**os.environ, 'LC_ALL':'C'})
    return {k.strip():v.strip() for k,sep,v in (s.partition(':') for s in text.splitlines()) if sep}


def internet_bearer():
    modem = mm_properties('-m','any')
    for key, path in modem.items():
        if not key.startswith('modem.generic.bearers.value['):
            continue
        props = mm_properties('-b',path)
        if props.get('bearer.status.connected') != 'yes':
            continue
        apn = props.get('bearer.properties.apn','')
        if not apn or apn.lower() in ('--','ims','sos','emergency') or len(apn)>100:
            continue
        if props.get('bearer.properties.apn-type','--') not in ('--','default','internet'):
            continue
        dev = props.get('bearer.status.interface')
        if not dev:
            continue
        pdn = 0
        for bit, family in enumerate(['4','6']):
            if props.get('bearer.ipv'+family+'-config.method','--') == '--':
                continue
            route = subprocess.check_output(['ip','-'+family,'route','show','default','dev',dev],
                                            timeout=3, text=True)
            if route.strip():
                pdn |= 1 << bit
        if pdn:
            return pdn,apn.encode('ascii')
    raise RuntimeError('Нет активного мобильного интернет-подключения')


def connection_reply(loc, fields, bearer):
    handle, request, network = (number(fields[i]) for i in (1,2,3))
    if network not in (0,1) or request not in (1,2):
        return
    body = tlv(1,'I',handle)+tlv(2,'I',request)+tlv(3,'I',1)
    if request == 1:
        pdn, name = bearer
        profile = struct.pack('<IB',pdn,len(name))+name
        body += struct.pack('<BH',16,len(profile))+profile
        types = number(fields.get(17,b'')) & 0x11
        if types:
            body += tlv(17,'Q',types)
        show(f'Канал {handle}: запрос открытия · WWAN {network} · APN {types:#x}')
    loc.call(0x53,body)
    show('Модем принял профиль подключения' if request == 1 else f'Канал {handle}: запрос закрытия')


def run(loc, profile, seconds, hint):
    hal = profile in ('hal','android-msb')
    msb = profile in ('msb','android-msb')
    desired = 2 if msb else 4
    mode = number(loc.call(0x4b)[16])
    if mode not in range(1,7):
        raise RuntimeError('Неизвестный исходный режим')
    try:
        lock = number(loc.call(0x3b)[16])
    except RuntimeError as e:
        if str(e) != 'LOC 0x3b: 4':
            raise
        # Busy is not a lock. START reports a locked engine separately.
        lock = None
    if lock not in (None,1):
        raise RuntimeError('GNSS заблокирован. Проверьте gnss-unlock.service')
    status = xtra(loc)
    show(f'XTRA {status} · исходный режим {mode}')
    if msb:
        if loc.call(0x43,tlv(1,'I',3)).get(18) != b'supl.google.com:7275':
            raise RuntimeError('Проверьте выбранный SUPL-сервер')
        bearer = internet_bearer()
        show('SUPL Google · мобильный интернет подключён')
    with ExitStack() as cleanup:
        loc.call(0x21, tlv(1,'Q',0x3000001 | (0x2070 if msb else 0x70 if hal else 0)))
        try:
            loc.call(0x88,tlv(16,'Q',15)+tlv(17,'Q',15))
        except RuntimeError as e:
            if str(e) != 'LOC 0x88: 4':
                raise
            show('Движок занят, сохраняю доступный набор отчётов')
        if hal:
            supl = number(loc.call(0x55,tlv(1,'Q',4))[18])
            if supl not in (1,2,3,4):
                raise RuntimeError('Неизвестная версия SUPL')
            show(f'SUPL {supl} → 2 (2.0) на время проверки')
            switch(loc, cleanup, 0x55, 0x54, supl, 2)
            send_utc(loc)
            if hint:
                loc.call(0x39,hint)
                show('Начальная позиция принята')
        switch(loc, cleanup, 0x4b, 0x4a, mode, desired)
        if msb:
            show('Модем принял запрос MSB')
            if not hal:
                send_utc(loc)
        loc.call(0x22,start_request())
        cleanup.callback(loc.call, 0x23, tlv(1,'B',SESSION))
        channel_requests = 0
        if msb:
            active = number(loc.call(0x4b)[16])
            show(f'Режим клиента после запуска {active} (MSB = 2)')
        show('Высокая точность · интервал 1 с')
        end = time.monotonic()+seconds
        latest = {}
        fix = False
        last = 0
        while time.monotonic() < end:
            loc.sock.settimeout(max(.01,min(2,end-time.monotonic())))
            try:
                packet, peer = loc.receive()
            except TimeoutError:
                continue
            if peer != loc.peer or len(packet)<7 or packet[0]!=4 or number(packet[5:7])!=len(packet)-7:
                continue
            msg = number(packet[3:5])
            f = unpack(packet[7:])
            if msg == 0x24 and number(f[2]) == SESSION:
                code = number(f[1])
                if code > 1:
                    raise RuntimeError(f'Модем завершил сеанс, код {code}')
                if code == 0 and 16 in f and 17 in f:
                    fix = True
                    show('Модем определил координаты')
            elif msg == 0x31 and msb:
                if number(f[2]) == 1 and number(f[3]) in (0,1):
                    channel_requests += 1
                connection_reply(loc,f,bearer)
            elif msg == 0x28 and (hal or msb):
                send_utc(loc)
            elif msg == 0x29 and (hal or msb):
                status = xtra(loc)
                show('Запрос XTRA · данные '+status)
            elif msg == 0x2a and hal and hint:
                loc.call(0x39,hint)
            elif msg == 0x86:
                m = measurements(f)
                now = time.monotonic()
                latest[m['system']] = now,m
                if now-last >= .95:
                    last = now
                    rows = [r for t,r in latest.values() if now-t < 1.8]
                    counts = ' · '.join(f"{r['system']} {r['satellites']}" for r in rows)
                    totals = [sum(r[key] for r in rows) for key in
                              ('almanac','ephemeris','bit_edge','milliseconds')]
                    clock = next((r['clock_uncertainty_ms'] for r in rows if 'clock_uncertainty_ms' in r),None)
                    detail = 'Альманах %d · эфемериды %d · границы битов %d · полное время %d' % tuple(totals)
                    if clock is not None:
                        detail += f' · погрешность часов {clock:.1f} мс'
                    show(f'{counts} · {detail} · XTRA {status}')
    summary = 'Координаты получены.' if fix else 'Фиксации нет.'
    if msb:
        summary += f' Запросов канала: {channel_requests}. Обмен SUPL не проверен.'
    show('Сеанс завершён. ' + summary)


def baseline(seconds):
    for _ in range(seconds):
        data = subprocess.check_output(['mmcli','-m','any','--location-get'],
                                       timeout=5, text=True)
        sentences = [s.split('*')[0].split(',') for s in data.split('$')[1:]]
        counts = [s[0][:2]+' '+s[3] for s in sentences if len(s)>3 and s[0].endswith('GSV') and s[2]=='1']
        fixes = [s[2] for s in sentences if len(s)>2 and s[0].endswith('GSA')]
        if not counts and not fixes:
            show('Нет NMEA. Включите GPS Test для наблюдения.')
        else:
            show(' · '.join(counts + [('3D' if '3' in fixes else '2D' if '2' in fixes else 'Без фиксации')]))
        time.sleep(1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('profile', choices=['system','standalone','msb','hal','android-msb'])
    p.add_argument('--seconds',type=int,default=60)
    p.add_argument('--stdin-position',action='store_true')
    args = p.parse_args()
    if not 1 <= args.seconds <= 900:
        p.error('1–900 seconds')
    hint = initial_position(sys.stdin.readline()) if args.stdin_position and args.profile in ('hal','android-msb') else b''
    if args.profile == 'system':
        return baseline(args.seconds)
    with open(Path(os.environ['XDG_RUNTIME_DIR'])/'op6t-gnss.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with socket.socket(socket.AF_QIPCRTR,socket.SOCK_DGRAM) as sock:
            run(Loc(sock),args.profile,args.seconds,hint)


if __name__ == '__main__':
    signal.signal(signal.SIGTERM,signal.default_int_handler)
    try:
        main()
    except KeyboardInterrupt:
        show('Остановлено')
    except Exception as exc:
        show(f'Ошибка: {exc or type(exc).__name__}. Проверьте режим модема. LOC 4 — приёмник занят.')
        sys.exit(1)
