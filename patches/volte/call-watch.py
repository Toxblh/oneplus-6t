"""For every call: did it go over LTE (VoLTE), 3G or 2G, and was IMS registered. Reads only, logs no numbers. Root, on the phone.
Sleeps until ModemManager logs a call. usage: call-watch.py | call-watch.py now"""
import socket, struct, subprocess, sys, time

MODE = {0: "?", 1: "CDMA", 2: "GSM", 3: "UMTS", 4: "LTE"}  # QmiVoiceCallMode
STATE = {1: "исходящий вызов", 2: "входящий", 3: "разговор", 4: "набор", 5: "гудки", 6: "удержание", 7: "ожидание", 8: "отбой", 9: "конец", 10: "подготовка"}
IMS = {0: "нет", 1: "регистрируется", 2: "есть", 3: "ограничена"}


def tlvs(b):
    out, o = {}, 0
    while o + 3 <= len(b):
        t, n = struct.unpack_from("<BH", b, o)
        out[t] = b[o + 3:o + 3 + n]
        o += 3 + n
    return out


def calls(v):
    """TLV 0x10 of Get All Call Info: count, then id state type direction mode multiparty als"""
    return [(c[0], STATE.get(c[1], c[1]), "от нас" if c[3] == 1 else "к нам", MODE.get(c[4], c[4]))
            for c in (v[1 + 7 * i:8 + 7 * i] for i in range(v[0] if v else 0))]


def client(svc):
    s = socket.socket(42, socket.SOCK_DGRAM)
    s.settimeout(2)
    s.sendto(struct.pack("<5I", 10, svc, 0, 0, 0), (s.getsockname()[0], 0xFFFFFFFE))
    while True:
        cmd, sv, _, node, port = struct.unpack("<5I", s.recv(64)[:20])
        if sv == svc:
            break
        if cmd == 4 and not sv:
            raise OSError("нет службы QMI %d" % svc)
    s.connect((node, port))
    return s


def ask(s, msg, body=b""):
    s.send(struct.pack("<BHHH", 0, 1, msg, len(body)) + body)
    while True:
        d = s.recv(8192)
        fl, _, m, _ = struct.unpack_from("<BHHH", d)
        if fl == 2 and m == msg:
            return tlvs(d[7:])


def snapshot():
    with client(0x09) as v, client(0x21) as i:
        ask(i, 0x33, struct.pack("<BHI", 0x10, 4, 0))  # IMSA answers only a client bound to a subscription
        r = ask(i, 0x20).get(0x12)
        return calls(ask(v, 0x2F).get(0x10, b"")), IMS.get(struct.unpack("<I", r)[0], "?") if r else "?"


assert calls(bytes([1, 1, 5, 0, 1, 3, 0, 0])) == [(1, "гудки", "от нас", "UMTS")]
assert calls(b"") == calls(b"\0") == []
assert tlvs(b"\x02\x04\0\0\0\0\0\x10\x01\0\x07") == {2: b"\0\0\0\0", 0x10: b"\x07"}
if __name__ == "__main__":
    if sys.argv[1:] == ["now"]:
        print(*snapshot())
        sys.exit()
    log = subprocess.Popen(["journalctl", "-fn0", "-ocat", "-uModemManager", "-gcall state changed: unknown"], stdout=subprocess.PIPE)
    for _ in log.stdout:
        last, seen, start = None, False, time.time()
        while time.time() < start + 7200:
            try:
                now = snapshot()
            except OSError as e:
                now = ([], "модем не ответил: %s" % e)
            if now != last:
                print("; ".join(" ".join(map(str, c)) for c in now[0]) or "звонков нет", "| IMS:", now[1], flush=True)
                last = now
            seen = seen or bool(now[0])
            if not now[0] and (seen or time.time() > start + 5):
                break
            time.sleep(1)
