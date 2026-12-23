"""Answer Qualcomm LOC time requests without starting positioning."""
import argparse
import socket
import subprocess
import time

from gnss import Loc, number, tlv


def send_utc(loc):
    state = subprocess.check_output(
        ['timedatectl', 'show', '-p', 'NTPSynchronized', '--value'],
        text=True, timeout=3).strip()
    if state != 'yes':
        print('UTC skipped: system clock not synchronized', flush=True)
        return False
    # Allow 1 s for clock and transport error, not a measured NTP offset.
    now_ms = time.time_ns() // 1_000_000
    loc.call(0x38, tlv(1, 'Q', now_ms) + tlv(2, 'I', 1000))
    print('UTC accepted by LOC', flush=True)
    return True


def listen(loc, seconds):
    loc.call(0x21, tlv(1, 'Q', 0x10))
    print('Listening for UTC requests', flush=True)
    deadline = time.monotonic() + seconds
    while (remaining := deadline - time.monotonic()) > 0:
        loc.sock.settimeout(remaining)
        try:
            data, peer = loc.sock.recvfrom(4096)
        except TimeoutError:
            return
        if (peer == loc.peer and len(data) >= 7 and data[0] == 4
                and number(data[3:5]) == 0x28 and number(data[5:7]) == len(data)-7):
            print('LOC requested UTC', flush=True)
            send_utc(loc)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--seconds', type=int, default=60)
    parser.add_argument('--send-now', action='store_true')
    args = parser.parse_args()
    with socket.socket(socket.AF_QIPCRTR, socket.SOCK_DGRAM) as sock:
        client = Loc(sock)
        if args.send_now:
            send_utc(client)
        if args.seconds > 0:
            listen(client, args.seconds)
