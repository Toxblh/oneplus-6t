"""Read LOC state and optionally observe reports. Never requests a position."""
import argparse
import json
import socket
import struct
import time

from gnss import Loc, SV, number, tlv, unpack

QUERIES = {
    0x3b: (b'', ['engine_lock']),
    0x3d: (b'', ['sbas']),
    0x3f: (b'', ['nmea_mask']),
    0x41: (b'', ['low_power']),
    0x4b: (b'', ['mode']),
    0x5f: (tlv(1, 'I', 15), ['allow_position', 'filter_sv', 'store_assist', 'faster_ttff']),
}
EVENTS = {0x28: 'time', 0x29: 'predicted_orbits', 0x2a: 'approx_position'}
SYSTEM = {1: 'GPS', 2: 'Galileo', 5: 'GLONASS', 6: 'BeiDou', 7: 'QZSS', 8: 'NavIC'}


def settings(loc):
    report = {}
    try:
        data = loc.call(0x1e)[16]
        if number(data[:2]) != len(data)-2:
            raise ValueError('message bitmap length')
        bits = number(data[2:])
        report['supported'] = {hex(k): bool(bits & (1 << k)) for k in
                               (0x86, 0x87, 0x88, 0xb6, 0xb7, 0xb8, 0xbf)}
    except (RuntimeError, KeyError, ValueError, TimeoutError) as e:
        report['bitmap_error'] = str(e)
    for msg, (body, names) in QUERIES.items():
        try:
            fields = loc.call(msg, body)
            for tag, name in enumerate(names, 16):
                report[name] = number(fields[tag]) if tag in fields else None
        except (RuntimeError, TimeoutError) as e:
            report[hex(msg)] = str(e)
    # This firmware may only return the first field of a combined query.
    for bit, name in ((0, 'supl_security'), (2, 'supl_version'), (3, 'lpp'), (4, 'a_glonass')):
        try:
            fields = loc.call(0x55, tlv(1, 'Q', 1 << bit))
            report[name] = number(fields[16 + bit]) if 16 + bit in fields else None
        except (RuntimeError, TimeoutError) as e:
            report[name] = str(e)
    return report


def measurements(f):
    system = number(f[3])
    block = f.get(27, b'\0')
    if not block or len(block) != 1 + block[0]*SV.size:
        raise ValueError('unexpected SV record size')
    rows = list(SV.iter_unpack(block[1:]))
    status = [r[6] & r[7] for r in rows]
    result = dict(system=SYSTEM.get(system, system), satellites=len(rows),
                  code_phase=sum(bool(v & 1) for v in status),
                  milliseconds=sum(bool(v & 4) for v in status),
                  bit_edge=sum(bool(v & 8) for v in status),
                  ephemeris=sum(bool(r[5] & 1) for r in rows),
                  almanac=sum(bool(r[5] & 2) for r in rows),
                  direction=sum(bool(r[3] & 32) for r in rows),
                  max_cn0=max((r[8]/10 for r in rows), default=None))
    if 24 in f:
        clock, week, ms, bias, uncertainty = struct.unpack('<IHIff', f[24])
        result.update(clock_system=SYSTEM.get(clock, clock), week=week,
                      clock_uncertainty_ms=uncertainty)
        if clock == 1 and week != 65535 and ms < 604800000:
            # GPS minus UTC is 18 s on the target date. Coarse week-error check only.
            result['gps_minus_host_s'] = round(315964800 + week*604800 +
                                               (ms-bias)/1000 - 18 - time.time(), 1)
    return result


def watch(loc, seconds):
    # Register on our own QRTR port. No START/STOP or constellation configuration.
    loc.call(0x21, tlv(1, 'Q', 0x3000070))
    end = time.monotonic()+seconds
    packets = 0
    while time.monotonic() < end:
        loc.sock.settimeout(max(.01, end-time.monotonic()))
        try:
            packet, peer = loc.sock.recvfrom(65535)
        except TimeoutError:
            break
        if peer != loc.peer or len(packet) < 7 or packet[0] != 4:
            continue
        msg = number(packet[3:5])
        if msg in EVENTS:
            item = dict(request=EVENTS[msg])
        elif msg == 0x87:
            item = dict(polynomial_event=True)
        elif msg == 0x86:
            item = measurements(unpack(packet[7:]))
        else:
            continue
        print(json.dumps(item), flush=True)
        packets += 1
    print(json.dumps(dict(events=packets)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--watch', type=int, default=0, metavar='SECONDS')
    args = parser.parse_args()
    with socket.socket(socket.AF_QIPCRTR, socket.SOCK_DGRAM) as sock:
        client = Loc(sock)
        print(json.dumps(settings(client), indent=2), flush=True)
        if args.watch > 0:
            watch(client, args.watch)
