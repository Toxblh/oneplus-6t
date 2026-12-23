"""Run from ~/tuner-gnss (python3 - < check.py) after A/B boot."""
import socket
import subprocess
import os
from gnss import Loc, tlv, number

def idle():
    output = subprocess.check_output(['mmcli','-m','any','--voice-list-calls'],
        stderr=subprocess.STDOUT,env={**os.environ,'LC_ALL':'C'})
    if output.strip() != b'No calls were found':
        raise RuntimeError('Not idle')

def tls(loc):
    return number(loc.call(0x55,tlv(1,'Q',64))[22])

idle()
with socket.socket(socket.AF_QIPCRTR,socket.SOCK_DGRAM) as sock:
    loc = Loc(sock)
    supported = number(loc.call(0x1e)[16][2:])
    print({hex(m):bool(supported & (1<<m)) for m in (0x86,0x87,0x88,0xb6,0xb7,0xb8,0xbf)})
    before = tls(loc)
    print('SUPL TLS code',before)
    if before == 1:
        idle()
        try:
            loc.call(0x54,tlv(22,'I',2))
            print('TLS 1.2 readback',tls(loc))
        except RuntimeError as exc:
            print(exc)
        finally:
            if tls(loc) != before:
                loc.call(0x54,tlv(22,'I',before))
            assert tls(loc) == before
