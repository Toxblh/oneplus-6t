#!/usr/bin/python3 -I
"""Qualcomm LOC v02 over QRTR. No location session or root access needed."""
from collections import deque
import socket
import struct
import sys
import time



def tlv(tag, fmt, value):
    data = struct.pack('<' + fmt, value)
    return struct.pack('<BH', tag, len(data)) + data


def unpack(data):
    fields = {}
    while data:
        tag, size = struct.unpack_from('<BH', data)
        if size + 3 > len(data):
            raise ValueError('short TLV')
        fields[tag] = data[3:3+size]
        data = data[3+size:]
    return fields


def number(data):
    return int.from_bytes(data, 'little')


class Loc:
    def __init__(self, sock):
        self.sock = sock
        self.tx = 0
        self.pending = deque(maxlen=128)
        local, _ = sock.getsockname()
        sock.sendto(struct.pack('<5I', 10, 16, 0, 0, 0), (local, 0xfffffffe))
        sock.settimeout(2)
        while True:
            packet, source = sock.recvfrom(512)
            if source != (local, 0xfffffffe):
                continue
            cmd, service, version, node, port = struct.unpack_from('<5I', packet)
            if not service:
                raise RuntimeError('LOC unavailable')
            if cmd == 4 and service == 16 and node == 0:
                self.peer = node, port
                break

    def receive(self):
        if self.pending:
            return self.pending.popleft(), self.peer
        return self.sock.recvfrom(65535)

    def call(self, msg, body=b''):
        self.tx += 1
        self.sock.sendto(struct.pack('<BHHH', 0, self.tx, msg, len(body)) + body, self.peer)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            self.sock.settimeout(max(.01, deadline - time.monotonic()))
            packet, peer = self.sock.recvfrom(65535)
            if peer != self.peer or len(packet) < 7:
                continue
            kind, tx, code, length = struct.unpack_from('<BHHH', packet)
            if len(packet) != length + 7:
                continue
            if code != msg:
                # An ATL open/close or assistance request can race a synchronous reply.
                if kind == 4 and code in (0x24,0x28,0x29,0x2a,0x31,0x86,0x87):
                    self.pending.append(packet)
                continue
            fields = unpack(packet[7:])
            if kind == 2 and tx == self.tx:
                result, error = struct.unpack('<HH', fields[2])
                if result:
                    raise RuntimeError(f'QMI {msg:#x}: {error}')
                if msg in (0x1e, 0x21, 0x22, 0x23):
                    return fields
            if kind == 4:
                if number(fields[1]):
                    raise RuntimeError(f'LOC {msg:#x}: {number(fields[1])}')
                return fields
        raise TimeoutError()

from math import atan2, cos, degrees, dist, hypot, sin, sqrt, isfinite

C = 299792458.
SYSTEMS = {1: 1, 5: 2, 6: 4, 2: 8}
SV = struct.Struct('<HBIHBBQQHHiIffffBfBfffdBff')


def solve(obs):
    # One receiver clock offset per time scale. Never use a modem fix as seed.
    systems = sorted({key[0] for key in obs})
    n = 3 + len(systems)
    if len(obs) < n or not systems:
        return None
    x = [0.] * n
    for _ in range(12):
        normal = [[0.] * (n+1) for _ in x]
        errors = []
        for (system, sv), (sat, rho) in obs.items():
            r = dist(sat, x[:3])
            j = 3 + systems.index(system)
            error = rho - r - x[j]
            errors.append(error)
            row = [(x[i]-sat[i])/r for i in range(3)] + [0.] * len(systems)
            row[j] = 1.
            for i, a in enumerate(row):
                for k, b in enumerate(row + [error]):
                    normal[i][k] += a*b
        for i in range(n):
            p = max(range(i,n), key=lambda j: abs(normal[j][i]))
            normal[i], normal[p] = normal[p], normal[i]
            scale = normal[i][i]
            if abs(scale) < 1e-7:
                return None
            normal[i] = [v/scale for v in normal[i]]
            for j in range(n):
                if i != j:
                    normal[j] = [a-normal[j][i]*b for a,b in zip(normal[j], normal[i])]
        delta = [row[-1] for row in normal]
        x = [a+b for a,b in zip(x,delta)]
        if max(map(abs,delta)) < .01:
            if max(map(abs,errors)) > 100:
                return None
            a,b,z = x[:3]
            p = hypot(a,b)
            lat = atan2(z,p)
            for _ in range(8):
                radius = 6378137/sqrt(1-.00669437999*sin(lat)**2)
                lat = atan2(z+.00669437999*radius*sin(lat),p)
            if -1000 < p/cos(lat)-radius < 12000:
                return degrees(lat), degrees(atan2(b,a))
            return None


def observe(f, mask, orbits, obs):
    system = number(f[3])
    if not (mask & SYSTEMS.get(system,0)) or 27 not in f:
        return
    if system == 5 and 25 in f:
        cycle, day, ms, bias, unc = struct.unpack('<BHIff', f[25])
        if not (1 <= cycle < 255 and 1 <= day <= 1461):
            return
        base = ((cycle-1)*1461 + day-1)*86400
        period = 86400
    elif system != 5 and 24 in f:
        clock, week, ms, bias, unc = struct.unpack('<IHIff', f[24])
        if clock != system or week == 65535:
            return
        period = 604800
        base = 0 if system == 1 else week*period
    else:
        return
    for rec in SV.iter_unpack(f[27][1:]):
        sv, _, _, valid, health, _, known, status, cn, _, _, tx, sub, sigma = rec[:14]
        if (known & status & 5) != 5 or cn == 0 or sv not in orbits:
            continue
        if valid & 1 and not health:
            continue
        poly = orbits[sv]
        if not {16,17,18}.issubset(poly):
            continue
        t0, = struct.unpack('<d',poly[2])
        dt = base + (tx+sub)/1000 - t0
        if system == 1:
            dt = (dt+period/2)%period-period/2
        if abs(dt) > 900:
            continue
        clock = sum(v*dt**i for i,v in enumerate(struct.unpack('<4f',poly[18])))
        travel = ((ms-bias-tx-sub+clock)/1000) % period
        if not .04 < travel < .14:
            continue
        coeff = struct.unpack('<9d',poly[17])
        xyz = [v + sum(coeff[3*i+j]*dt**(j+1) for j in range(3))
               for i,v in enumerate(struct.unpack('<3d',poly[16]))]
        angle = 7.292115e-5*travel
        x,y,z = xyz
        sat = x*cos(angle)+y*sin(angle), y*cos(angle)-x*sin(angle), z
        if all(map(isfinite,sat)):
            obs[system,sv] = sat, C*travel


def run(loc, mask):
    loc.call(0x21, tlv(1,'Q',0x3000000))
    try:
        loc.call(0x88,tlv(16,'Q',15)+tlv(17,'Q',15))
    except RuntimeError as e:
        if str(e) != 'LOC 0x88: 4':
            raise
        print('Модем занят. Использую доступные измерения.', flush=True)
    loc.call(0x22,tlv(1,'B',43)+tlv(16,'I',1)+tlv(17,'I',3))
    orbits, obs = {}, {}
    last = count = 0
    try:
        deadline = time.monotonic()+60
        while time.monotonic() < deadline:
            loc.sock.settimeout(4)
            data, peer = loc.sock.recvfrom(65535)
            if peer != loc.peer or data[0] != 4:
                continue
            code = number(data[3:5])
            f = unpack(data[7:])
            if code == 0x87:
                sv = number(f[1])
                if number(f[3]) & number(f[4]) & 4:
                    orbits.pop(sv,None)
                else:
                    orbits[sv] = f
            if code != 0x86:
                continue
            seq = number(f[1])
            if seq <= last:
                fix = solve(obs)
                if fix:
                    print('%.6f°, %.6f° · %d спутн.' % (*fix,len(obs)), flush=True)
                    return
                print(f'Измерений {count} · орбит {len(orbits)} · пригодно {len(obs)}',flush=True)
                obs.clear()
                count = 0
            last = seq
            if mask & SYSTEMS.get(number(f[3]),0):
                count += f.get(27,b'\0')[0]
            observe(f,mask,orbits,obs)
        print('За минуту координаты не определены.')
    finally:
        loc.call(0x23,tlv(1,'B',43))


if __name__ == '__main__':
    mask = int(sys.argv[1])
    if not 0 < mask < 16:
        sys.exit(2)
    with socket.socket(socket.AF_QIPCRTR, socket.SOCK_DGRAM) as sock:
        run(Loc(sock),mask)
