#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
#
# nfcd — NFC tag reader and NDEF writer on top of the Linux kernel NFC stack
# (generic netlink "nfc" family + AF_NFC raw sockets).
#
# Runs as root (START_POLL needs CAP_NET_ADMIN). Prints one JSON object per
# line to stdout: {"event": "status"|"tag"|"lost"|"error", ...}.
# Under systemd it is socket-activated (nfc-reader.socket, Accept=yes), so
# stdout is the client's Unix socket.
#
# Card identification tables (MIFARE Ultralight/NTAG GET_VERSION mapping,
# page counts) are ported from Flipper Zero firmware,
# lib/nfc/protocols/mf_ultralight/mf_ultralight.c,
# Copyright (C) Flipper Devices Inc., GPL-3.0.
#
# Only explicit Type 2 NDEF writes. For bank
# cards only the public PPSE/SELECT data (AIDs, labels) is read; GPO /
# READ RECORD (which would return the PAN) are never sent.

import ctypes, errno, json, os, select, signal, socket, struct, sys, time

if sys.flags.isolated:
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import classic
import flipper_cards
import tagops

# ---------------------------------------------------------------- netlink
NETLINK_GENERIC, SOL_NETLINK, NETLINK_ADD_MEMBERSHIP = 16, 270, 1
NLM_F_REQUEST, NLM_F_ACK, NLM_F_DUMP = 1, 4, 0x300
NLMSG_ERROR, NLMSG_DONE, GENL_ID_CTRL = 2, 3, 0x10
CTRL_CMD_GETFAMILY, CTRL_ATTR_FAMILY_ID, CTRL_ATTR_FAMILY_NAME, CTRL_ATTR_MCAST_GROUPS = 3, 1, 2, 7

# linux/nfc.h
CMD_GET_DEVICE, CMD_DEV_UP, CMD_START_POLL, CMD_STOP_POLL, CMD_GET_TARGET = 1, 2, 6, 7, 8
EV_TARGETS_FOUND, EV_TARGET_LOST = 9, 12
A_DEV_INDEX, A_DEV_NAME, A_PROTOCOLS, A_TARGET_INDEX = 1, 2, 3, 4
A_SENS_RES, A_SEL_RES, A_NFCID1, A_SENSB_RES, A_SENSF_RES = 5, 6, 7, 8, 9
A_IM_PROTOCOLS, A_TM_PROTOCOLS = 13, 14
A_ISO15693_DSFID, A_ISO15693_UID, A_ATS = 26, 27, 32
P_JEWEL, P_MIFARE, P_FELICA, P_ISO14443, P_NFC_DEP, P_ISO14443_B, P_ISO15693 = 1, 2, 3, 4, 5, 6, 7
PROTO_NAMES = {P_JEWEL: "Jewel/Topaz (Type 1)", P_MIFARE: "MIFARE (NFC-A, Type 2 / Classic)",
               P_FELICA: "FeliCa (NFC-F, Type 3)", P_ISO14443: "ISO 14443-4 A (ISO-DEP)",
               P_NFC_DEP: "NFC-DEP (P2P)", P_ISO14443_B: "ISO 14443-4 B (ISO-DEP)",
               P_ISO15693: "ISO 15693 (NFC-V, Type 5)"}
AF_NFC, NFC_SOCKPROTO_RAW = 39, 0


def attrs_pack(attrs):
    out = b""
    for t, v in attrs:
        if isinstance(v, int):
            v = struct.pack("=I", v)
        elif isinstance(v, str):
            v = v.encode() + b"\0"
        out += struct.pack("=HH", 4 + len(v), t) + v + b"\0" * (-len(v) % 4)
    return out


def attrs_parse(buf):
    d, i = {}, 0
    while i + 4 <= len(buf):
        ln, t = struct.unpack_from("=HH", buf, i)
        if ln < 4:
            break
        d[t & 0x3FFF] = buf[i + 4:i + ln]
        i += (ln + 3) & ~3
    return d


def u(b):  # little-endian unsigned of any width
    return int.from_bytes(b, "little")


class Genl:
    def __init__(self):
        self.s = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, NETLINK_GENERIC)
        self.s.bind((0, 0))
        self.seq = 0
        fam = self.request(GENL_ID_CTRL, CTRL_CMD_GETFAMILY, [(CTRL_ATTR_FAMILY_NAME, "nfc")])[0]
        self.fam = u(fam[CTRL_ATTR_FAMILY_ID])
        self.groups = {}
        g = fam.get(CTRL_ATTR_MCAST_GROUPS, b"")
        for grp in attrs_parse(g).values():
            ga = attrs_parse(grp)
            self.groups[ga[1].rstrip(b"\0").decode()] = u(ga[2])

    def request(self, fam, cmd, attrs, dump=False):
        self.seq += 1
        body = struct.pack("=BBH", cmd, 1, 0) + attrs_pack(attrs)
        flags = NLM_F_REQUEST | NLM_F_ACK | (NLM_F_DUMP if dump else 0)
        self.s.send(struct.pack("=IHHII", 16 + len(body), fam, flags, self.seq, 0) + body)
        res = []
        while True:
            data = self.s.recv(65536)
            i = 0
            while i < len(data):
                ln, typ, _, seq, _ = struct.unpack_from("=IHHII", data, i)
                msg = data[i + 16:i + ln]
                i += (ln + 3) & ~3
                if seq != self.seq:
                    continue
                if typ == NLMSG_DONE:
                    return res
                if typ == NLMSG_ERROR:
                    err = struct.unpack_from("=i", msg)[0]
                    if err:
                        raise OSError(-err, os.strerror(-err))
                    return res
                res.append(attrs_parse(msg[4:]))

    def nfc(self, cmd, attrs, dump=False):
        return self.request(self.fam, cmd, attrs, dump)

    def events(self):
        e = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, NETLINK_GENERIC)
        e.bind((0, 0))
        e.setsockopt(SOL_NETLINK, NETLINK_ADD_MEMBERSHIP, self.groups["events"])
        return e


def wait_event(ev, want, timeout):
    end = time.monotonic() + timeout
    while (left := end - time.monotonic()) > 0:
        if not select.select([ev], [], [], left)[0]:
            break
        data = ev.recv(65536)
        if len(data) >= 20 and data[16] in want:
            return data[16]
    return None


# ------------------------------------------------------------ raw socket
libc = ctypes.CDLL(None, use_errno=True)


class TagIOError(Exception):
    pass


class Tag:
    """Connected AF_NFC raw socket. Any transceive error kills the socket
    (kernel rawsock_report_error), so the caller must re-poll."""

    def __init__(self, dev, target, proto):
        self.s = socket.socket(AF_NFC, socket.SOCK_SEQPACKET, NFC_SOCKPROTO_RAW)
        addr = struct.pack("=HxxIII", AF_NFC, dev, target, proto)
        if libc.connect(self.s.fileno(), addr, len(addr)) < 0:
            e = ctypes.get_errno()
            self.s.close()
            raise OSError(e, "connect: " + os.strerror(e))
        self.s.settimeout(1.5)

    def tx(self, data):
        try:
            self.s.send(bytes(data))
            r = self.s.recv(4096)
        except OSError as e:
            raise TagIOError(str(e))
        if not r:
            raise TagIOError("empty response")
        return r[1:]  # strip the 1-byte rawsock header

    def close(self):
        self.s.close()


# ----------------------------------------------------------------- tables
UID_MFR = {0x02: "STMicroelectronics", 0x04: "NXP", 0x05: "Infineon", 0x07: "Texas Instruments",
           0x08: "(случайный UID)", 0x16: "EM Microelectronic", 0x1D: "Shanghai Fudan",
           0x28: "Silicon Craft", 0x2E: "Shanghai Quanray", 0x44: "Gentag"}

SAK_TYPES = {0x00: "MIFARE Ultralight / NTAG", 0x08: "MIFARE Classic 1K (или Plus 2K SL1)",
             0x09: "MIFARE Mini", 0x10: "MIFARE Plus 2K SL2", 0x11: "MIFARE Plus 4K SL2",
             0x18: "MIFARE Classic 4K (или Plus 4K SL1)", 0x20: "ISO 14443-4 (DESFire / Plus SL3 / смарт-карта)",
             0x28: "SmartMX с эмуляцией Classic 1K", 0x38: "SmartMX с эмуляцией Classic 4K",
             0x88: "MIFARE Classic 1K (Infineon)", 0x98: "MIFARE Pro (Gemplus)"}

CLASSIC_SAKS = {0x08, 0x09, 0x18, 0x28, 0x38, 0x88, 0x10, 0x11, 0x01}

# Flipper: mf_ultralight_features[].device_name / .total_pages
UL_PAGES = {"Mifare Ultralight": 16, "Mifare Ultralight 11": 20, "Mifare Ultralight 21": 41,
            "NTAG213": 45, "NTAG215": 135, "NTAG216": 231, "NTAG I2C 1K": 231,
            "NTAG I2C 2K": 485, "NTAG I2C Plus 1K": 236, "NTAG I2C Plus 2K": 492}


def ul_type_by_version(v):
    """Port of Flipper mf_ultralight_get_type_by_version().
    v = 8-byte GET_VERSION response: header vendor type subtype major minor storage protocol."""
    subtype, major, minor, storage = v[3], v[4], v[5], v[6]
    if storage in (0x0B, 0x00):
        return "Mifare Ultralight 11"
    if storage == 0x0E:
        return "Mifare Ultralight 21"
    if storage == 0x0F:
        return "NTAG213"
    if storage == 0x11:
        return "NTAG215"
    if subtype == 5 and major == 2:
        if minor == 1 and storage in (0x13, 0x15):
            return "NTAG I2C 1K" if storage == 0x13 else "NTAG I2C 2K"
        if minor == 2 and storage in (0x13, 0x15):
            return "NTAG I2C Plus 1K" if storage == 0x13 else "NTAG I2C Plus 2K"
        return "Mifare Ultralight"
    if storage == 0x13:
        return "NTAG216"
    return "Mifare Ultralight"


EMV_AIDS = {"A0000000031010": "Visa", "A0000000032010": "Visa Electron", "A0000000033010": "Visa Interlink",
            "A0000000038010": "Visa Plus", "A0000000041010": "Mastercard", "A0000000043060": "Maestro",
            "A0000000046000": "Cirrus", "A0000006581010": "МИР (кредит)", "A0000006582010": "МИР (дебет)",
            "A00000002501": "American Express", "A0000000651010": "JCB", "A0000001523010": "Discover",
            "A000000333010101": "UnionPay Debit", "A000000333010102": "UnionPay Credit",
            "A0000000042203": "Mastercard US Debit", "A0000000980840": "Visa US Common Debit"}

URI_PREFIX = ["", "http://www.", "https://www.", "http://", "https://", "tel:", "mailto:",
              "ftp://anonymous:anonymous@", "ftp://ftp.", "ftps://", "sftp://", "smb://", "nfs://",
              "ftp://", "dav://", "news:", "telnet://", "imap:", "rtsp://", "urn:", "pop:", "sip:",
              "sips:", "tftp:", "btspp://", "btl2cap://", "btgoep://", "tcpobex://", "irdaobex://",
              "file://", "urn:epc:id:", "urn:epc:tag:", "urn:epc:pat:", "urn:epc:raw:", "urn:epc:",
              "urn:nfc:"]


def hx(b, sep=" "):
    return sep.join("%02X" % x for x in b)


# -------------------------------------------------------------- parsers
def _ndef_wifi(pl):
    """Wi-Fi Simple Configuration fields from application/vnd.wfa.wsc."""
    out = []
    def parse(buf):
        i = 0
        while i + 4 <= len(buf):
            fid = int.from_bytes(buf[i:i+2], "big")
            ln = int.from_bytes(buf[i+2:i+4], "big")
            i += 4
            if i + ln > len(buf):
                return
            val = buf[i:i+ln]
            i += ln
            if fid == 0x100E:
                parse(val)
            elif fid == 0x1045:
                out.append(("WiFi SSID", val.decode("utf-8", "replace")))
            elif fid == 0x1027:
                out.append(("WiFi пароль", val.decode("utf-8", "replace")))
            elif fid == 0x1003 and len(val) == 2:
                auth = {0x0001: "Open", 0x0002: "WPA Personal", 0x0008: "WPA Enterprise",
                        0x0010: "WPA2 Enterprise", 0x0020: "WPA2 Personal",
                        0x0022: "WPA/WPA2 Personal"}.get(int.from_bytes(val, "big"), "Unknown")
                out.append(("WiFi защита", auth))
    parse(pl)
    return out


def ndef_records(buf):
    """Parse an NDEF message into [(kind, value)]."""
    out, i = [], 0
    while i < len(buf):
        h = buf[i]; i += 1
        tnf, sr, il = h & 7, h & 0x10, h & 0x08
        tlen = buf[i]; i += 1
        if sr:
            plen = buf[i]; i += 1
        else:
            plen = int.from_bytes(buf[i:i + 4], "big"); i += 4
        idlen = buf[i] if il else 0
        i += 1 if il else 0
        typ = bytes(buf[i:i + tlen]); i += tlen + idlen
        pl = bytes(buf[i:i + plen]); i += plen
        if tnf == 1 and typ == b"U" and pl:
            pre = URI_PREFIX[pl[0]] if pl[0] < len(URI_PREFIX) else ""
            import urllib.parse
            out.append(("URI", pre + urllib.parse.unquote(pl[1:].decode("utf-8", "replace"))))
        elif tnf == 1 and typ == b"T" and pl:
            ll = pl[0] & 0x3F
            enc = "utf-16" if pl[0] & 0x80 else "utf-8"
            out.append(("Текст [%s]" % pl[1:1 + ll].decode("ascii", "replace"),
                        pl[1 + ll:].decode(enc, "replace")))
        elif tnf == 1 and typ == b"Sp":
            out += [("Smart Poster: " + k, v) for k, v in ndef_records(pl)]
        elif tnf == 2 and typ == b"application/vnd.bluetooth.ep.oob":
            mac = pl[2:8][::-1]
            out.append(("Bluetooth MAC", hx(mac, ":")))
        elif tnf == 2 and typ == b"text/vcard":
            text = pl.decode("utf-8", "replace")
            lines = [line for line in text.replace("\r", "").split("\n")
                     if line and not line.startswith(("BEGIN:VCARD", "VERSION:", "END:VCARD"))]
            out.append(("Контакт", "\n".join(lines)))
        elif tnf == 2 and typ == b"application/vnd.wfa.wsc":
            out += _ndef_wifi(pl)
        elif tnf in (2, 4):
            t = typ.decode("ascii", "replace")
            try:
                v = pl.decode("utf-8")
                if not v.isprintable() and "\n" not in v:
                    raise ValueError
            except ValueError:
                v = hx(pl)
            out.append(("MIME " + t if tnf == 2 else "Внешний " + t, v))
        else:
            out.append(("TNF %d %s" % (tnf, typ.decode("ascii", "replace")), hx(pl)))
        if h & 0x40:  # ME
            break
    return out


def t2t_ndef(data):
    """data = tag memory from page 4. Returns NDEF message bytes or None."""
    i = 0
    while i < len(data):
        t = data[i]
        if t == 0x00:
            i += 1; continue
        if t == 0xFE:
            return None
        if i + 2 > len(data): return None
        ln = data[i + 1]; i += 2
        if ln == 0xFF:
            ln = int.from_bytes(data[i:i + 2], "big"); i += 2
        if i + ln > len(data): return None
        if t == 0x03:
            return data[i:i + ln]
        i += ln
    return None


def tlv(buf):
    """BER-TLV → list of (tag_hex, value_bytes), recursing into constructed tags."""
    out, i = [], 0
    while i < len(buf):
        if buf[i] in (0x00, 0xFF):
            i += 1; continue
        t0 = i
        if buf[i] & 0x1F == 0x1F:
            i += 1
            while buf[i] & 0x80:
                i += 1
        i += 1
        tag = buf[t0:i]
        ln = buf[i]; i += 1
        if ln & 0x80:
            n = ln & 0x7F
            ln = int.from_bytes(buf[i:i + n], "big"); i += n
        v = buf[i:i + ln]; i += ln
        out.append((tag.hex().upper(), v))
        if tag[0] & 0x20:
            out += tlv(v)
    return out


# ---------------------------------------------------------------- readers
class Session:
    """Collects sections; steps that fail are remembered so the next
    re-poll attempt skips them (the raw socket dies on any error)."""

    def __init__(self):
        self.sections, self.failed, self.done, self.state = [], set(), set(), {}

    def add(self, title, rows=None, mono=None):
        self.sections.append({"title": title, "rows": rows or [], "mono": mono})


def apdu(tag, cla, ins, p1, p2, data=b"", le=0):
    r = tag.tx(bytes([cla, ins, p1, p2]) + (bytes([len(data)]) + data if data else b"") + bytes([le]))
    return r[:-2], r[-2:].hex().upper()


def read_t2t(tag, s, step):
    if step("version"):
        v = tag.tx(b"\x60")
        s.state["ul_type"] = ul_type_by_version(v) if len(v) >= 8 else None
        s.state["version"] = v
    name = s.state.get("ul_type")
    if "version" in s.failed:
        name = "Mifare Ultralight / Ultralight C / NTAG203 (нет GET_VERSION)"
    if step("pages"):
        total = min(256, UL_PAGES.get(name, 256))
        pages = s.state.setdefault("pages", [])
        try:
            while len(pages) < total:
                chunk = tag.tx(bytes([0x30, len(pages)]))
                if len(chunk) < 16:
                    break
                if len(pages) >= 16 and chunk == bytes(sum(pages[:4], [])):
                    break  # address wrapped around (original Ultralight)
                pages += [list(chunk[i:i + 4]) for i in range(0, 16, 4)]
        finally:
            del pages[total:]
    pages = s.state.get("pages", [])
    rows = [("Тип", name or "?")]
    if "version" in s.state:
        rows.append(("GET_VERSION", hx(s.state["version"])))
    rows.append(("Прочитано страниц", "%d (%d байт)" % (len(pages), 4 * len(pages))))
    if len(pages) > 3:
        cc = pages[3]
        if cc[0] == 0xE1:
            rows.append(("Capability Container", "NDEF v%d.%d, %d байт, %s" % (
                cc[1] >> 4, cc[1] & 15, cc[2] * 8, "только чтение" if cc[3] & 0x0F else "запись разрешена")))
    s.add("MIFARE Ultralight / NTAG", rows)
    if len(pages) > 4:
        msg = t2t_ndef(bytes(sum(pages[4:], [])))
        if msg:
            s.add("NDEF", ndef_records(msg))
    if pages:
        try:
            s.sections.extend(flipper_cards.parse_ultralight(pages))
        except (IndexError, ValueError, KeyError):
            pass
        s.add("Дамп страниц", mono="\n".join(
            "%3d: %s  %s" % (i, hx(p), "".join(chr(c) if 32 <= c < 127 else "." for c in p))
            for i, p in enumerate(pages)))
        s.sections[-1]["pages"] = [hx(p) for p in pages]


def emv_suffix(fields):
    for key in ("5A", "57", "9F6B"):
        value = fields.get(key, b"").hex().partition("d")[0].rstrip("f")
        if 12 <= len(value) <= 19 and value.isdecimal():
            return "•••• " + value[-4:]
    return None


def read_type4(tag, s):
    def select(fid):
        return apdu(tag, 0, 0xa4, 0, 12, fid)[1] == "9000"

    if apdu(tag, 0, 0xa4, 4, 0, bytes.fromhex("D2760000850101"))[1] != "9000":
        return
    if not select(b"\xe1\x03"):
        return
    cc, sw = apdu(tag, 0, 0xb0, 0, 0, le=15)
    if sw != "9000" or len(cc) != 15 or cc[7:9] != b"\x04\x06":
        return
    limit = min(int.from_bytes(cc[3:5], "big"), 240)
    capacity = int.from_bytes(cc[11:13], "big")
    if not limit or cc[13] or not select(cc[9:11]):
        return
    nl, sw = apdu(tag, 0, 0xb0, 0, 0, le=2)
    length = int.from_bytes(nl, "big")
    if sw != "9000" or len(nl) != 2 or length + 2 > min(32768, capacity):
        return
    msg = bytearray()
    while len(msg) < length:
        offset = len(msg) + 2
        size = min(limit, length - len(msg))
        part, sw = apdu(tag, 0, 0xb0, offset >> 8, offset & 255, le=size)
        if sw != "9000" or len(part) != size:
            s.add("NDEF (Type 4)", [("Ошибка", "Неполное сообщение")])
            return
        msg.extend(part)
    s.add("NDEF (Type 4)", ndef_records(bytes(msg)) or [("NDEF", "пусто")])
    s.sections[-1]["ndef"] = msg.hex()


def read_jewel(tag, s, uid):
    if len(uid) < 4:
        return
    reply = tag.tx(bytes(3) + uid[:4])
    if len(reply) != 122 or reply[2:6] != uid[:4]:
        return
    memory = reply[2:]
    s.add("Topaz / Jewel", [("HR", hx(reply[:2])), ("Статическая память", "120 байт")])
    s.add("Дамп блоков", mono="\n".join(
        "%3d: %s" % (i // 8, hx(memory[i:i+8])) for i in range(0, 120, 8)))
    if memory[8] == 0xe1:
        msg = t2t_ndef(memory[12:104])
        if msg:
            s.add("NDEF (Type 1)", ndef_records(msg))


def desfire_command(tag, ins, payload=b""):
    """Wrapped native command, bounded continuation frames."""
    result = bytearray()
    for _ in range(24):
        part, sw = apdu(tag, 0x90, ins, 0, 0, payload)
        result.extend(part)
        if sw == "9100":
            return bytes(result)
        if sw != "91AF" or not part:
            return None
        ins, payload = 0xaf, b""
    return None


def desfire_files(tag, s, ids):
    # Only public plain standard/backup files. No authentication or writes.
    budget = 4096
    apps = {}
    for offset in range(0, min(24, len(ids)), 3):
        aid = ids[offset:offset+3]
        if len(aid) != 3 or desfire_command(tag, 0x5a, aid) is None:
            continue
        files = desfire_command(tag, 0x6f)
        if not files:
            continue
        rows, dump = [], []
        app = apps.setdefault(aid, {})
        for index in files[:16]:
            number = bytes([index])
            info = desfire_command(tag, 0xf5, number)
            if not info or len(info) < 4:
                continue
            name = {0:"Данные", 1:"Резервная копия", 2:"Значение",
                    3:"Линейные записи", 4:"Циклические записи"}.get(info[0], "Другой")
            label = "Файл %02X" % index
            if len(info) < 7 or info[0] not in (0, 1):
                rows.append((label, name))
                continue
            size = int.from_bytes(info[4:7], "little")
            rows.append((label, f"{name} · {size} байт"))
            if info[1] or 14 not in (info[2] >> 4, info[3] >> 4) or not budget or not size:
                continue
            n = min(size, 1024, budget)
            data = desfire_command(tag, 0xbd, number + bytes(3) + n.to_bytes(3, "little"))
            if data and len(data) == n:
                budget -= n
                app[index] = {"type": info[0], "size": size, "data": data}
                dump.append(f"{label} · {n}/{size}\n" + "\n".join(
                    hx(data[i:i+8]) for i in range(0, n, 8)))
        if rows:
            s.add("DESFire · " + aid[::-1].hex().upper(), rows, "\n".join(dump))
    try:
        s.sections.extend(flipper_cards.parse_desfire(apps))
    except (IndexError, ValueError, KeyError):
        pass


def read_isodep(tag, s, step, tgt):
    if step("ndef"):
        read_type4(tag, s)
    if step("desfire") and tgt.get("sens_res") == 0x0344 and tgt.get("sel_res") == 0x20:
        v = desfire_command(tag, 0x60)
        if v and len(v) >= 28:
            major = v[3]
            gen = {0: "EV0", 1: "EV1", 0x12: "EV2", 0x22: "EV2 XL", 0x33: "EV3"}.get(major, "v%d" % major)
            sz = 1 << (v[5] >> 1)
            rows = [("Тип", "MIFARE DESFire " + gen if v[1] == 1 else "NXP тип 0x%02X" % v[1]),
                    ("Аппаратная версия", "%d.%d" % (v[3], v[4])),
                    ("Программная версия", "%d.%d" % (v[10], v[11])),
                    ("Память", "%s%d байт" % ("> " if v[5] & 1 else "", sz)),
                    ("Произведено", "неделя %02X, 20%02X" % (v[26], v[27]))]
            ids = desfire_command(tag, 0x6a)
            if ids is not None and len(ids) % 3 == 0:
                aids = [ids[i:i+3][::-1].hex().upper() for i in range(0, len(ids), 3)]
                rows.append(("Приложения (AID)", ", ".join(aids) or "нет"))
            s.add("DESFire", rows)
            s.sections[-1]["version"] = v.hex()
            if ids and step("desfire_files"):
                desfire_files(tag, s, ids)
            return
    if step("emv"):
        fci, sw = apdu(tag, 0, 0xA4, 4, 0, b"2PAY.SYS.DDF01")
        if sw == "9000":
            t = tlv(fci)
            apps, cur = [], None
            for k, v in t:
                if k == "4F":
                    cur = {"aid": v.hex().upper()}; apps.append(cur)
                elif cur is not None and k == "50":
                    cur["label"] = v.decode("ascii", "replace")
                elif cur is not None and k == "87":
                    cur["prio"] = v[0]
            rows = []
            for a in apps:
                sel, sw = apdu(tag, 0, 0xA4, 4, 0, bytes.fromhex(a["aid"]))
                st = dict(tlv(sel)) if sw == "9000" else {}
                name = st.get("9F12", st.get("50", a.get("label", "").encode())).decode("ascii", "replace")
                rows.append((a["aid"], " · ".join(x for x in (EMV_AIDS.get(a["aid"]), name) if x)))
                suffix = emv_suffix(st)
                if suffix:
                    rows.append(("Номер карты (PAN)", suffix))
            s.add("Платёжная карта (EMV, только публичные данные)",
                  rows or [("PPSE", "приложения не найдены")])


def read_iso15693(tag, s, step):
    if step("v_info"):
        r = tag.tx(b"\x02\x2B")
        s.state["v_info"] = r
    info = s.state.get("v_info", b"")
    nblocks, bsize = 64, 4
    rows = []
    if len(info) >= 10 and info[0] == 0 and len(info) >= 10 + (info[1] & 15).bit_count() + bool(info[1] & 4):
        fl, i = info[1], 10
        if fl & 1:
            rows.append(("DSFID", "%02X" % info[i])); i += 1
        if fl & 2:
            rows.append(("AFI", "%02X" % info[i])); i += 1
        if fl & 4:
            nblocks, bsize = info[i] + 1, (info[i + 1] & 0x1F) + 1; i += 2
            rows.append(("Память", "%d блоков × %d байт" % (nblocks, bsize)))
        if fl & 8:
            rows.append(("IC reference", "%02X" % info[i]))
    if step("v_blocks"):
        blocks = s.state.setdefault("v_blocks", [])
        while len(blocks) < nblocks:
            r = tag.tx(bytes([0x02, 0x20, len(blocks)]))
            if not r or r[0] != 0:
                break
            blocks.append(r[1:])
    blocks = s.state.get("v_blocks", [])
    s.add("ISO 15693", rows + [("Прочитано блоков", str(len(blocks)))])
    if blocks:
        data = b"".join(blocks)
        if len(data) >= 4 and data[0] in (0xe1, 0xe2):
            msg = t2t_ndef(data[4 if data[0] == 0xe1 else 8:])
            if msg:
                s.add("NDEF (Type 5)", ndef_records(msg))
        s.add("Дамп блоков", mono="\n".join("%3d: %s" % (i, hx(b)) for i, b in enumerate(blocks)))


def describe_target(t):
    p = t["proto"]
    rows = [("Протокол", PROTO_NAMES.get(p, str(p)))]
    if t.get("nfcid1"):
        uid = t["nfcid1"]
        rows += [("UID", hx(uid)), ("Производитель", UID_MFR.get(uid[0], "0x%02X" % uid[0]))]
    if p in (P_MIFARE, P_ISO14443, P_JEWEL, P_NFC_DEP) and "sens_res" in t:
        rows += [("ATQA", "%04X" % t["sens_res"]), ("SAK", "%02X" % t["sel_res"])]
        if p != P_JEWEL:
            rows.append(("Тип по SAK", SAK_TYPES.get(t["sel_res"], "неизвестно")))
    if t.get("ats"):
        rows.append(("ATS", hx(t["ats"])))
    if t.get("sensb"):
        b = t["sensb"]
        rows += [("PUPI", hx(b[1:5])), ("Application data", hx(b[5:9])), ("Protocol info", hx(b[9:12]))]
    if t.get("sensf"):
        f = t["sensf"]
        if len(f) in (16, 18):
            f = b"\x01" + f
        rows += [("IDm", hx(f[1:9])), ("PMm", hx(f[9:17]))]
        if len(f) >= 19:
            rows.append(("System code", hx(f[17:19])))
    if t.get("v_uid"):
        uid = t["v_uid"][::-1]
        rows += [("UID", hx(uid)), ("Производитель", UID_MFR.get(uid[1], "0x%02X" % uid[1])),
                 ("DSFID", "%02X" % t.get("dsfid", 0))]
    return rows


def uid_of(t):
    return (t.get("nfcid1") or t.get("sensb") or t.get("sensf") or t.get("v_uid") or b"").hex()


# ---------------------------------------------------------------- main loop
def emit(**kw):
    sys.stdout.write(json.dumps(kw, ensure_ascii=False) + "\n")
    sys.stdout.flush()  # BrokenPipe here = client gone → exit


class Reader:
    def __init__(self):
        self.nl = Genl()
        devs = self.nl.nfc(CMD_GET_DEVICE, [], dump=True)
        if not devs:
            raise SystemExit("no NFC adapter")
        d = devs[0]
        self.dev = u(d[A_DEV_INDEX])
        self.name = d[A_DEV_NAME].rstrip(b"\0").decode()
        self.im = u(d[A_PROTOCOLS]) & ~(1 << P_NFC_DEP)  # NFC-DEP would swallow Android HCE
        self.ev = self.nl.events()
        try:
            self.nl.nfc(CMD_DEV_UP, [(A_DEV_INDEX, self.dev)])
        except OSError as e:
            if e.errno != errno.EALREADY:
                raise

    def poll(self, timeout):
        """Start polling; return the first target dict or None."""
        try:
            self.nl.nfc(CMD_START_POLL, [(A_DEV_INDEX, self.dev), (A_IM_PROTOCOLS, self.im)])
        except OSError as e:
            if e.errno != errno.EBUSY:  # EBUSY: still polling from last time
                raise
        if wait_event(self.ev, (EV_TARGETS_FOUND,), timeout) is None:
            return None
        for a in self.nl.nfc(CMD_GET_TARGET, [(A_DEV_INDEX, self.dev)], dump=True):
            protos = u(a.get(A_PROTOCOLS, b"\0"))
            t = {"idx": u(a[A_TARGET_INDEX]), "proto": next(
                (p for p in (P_ISO14443, P_ISO14443_B, P_MIFARE, P_FELICA, P_ISO15693, P_JEWEL, P_NFC_DEP)
                 if protos & (1 << p)), 0)}
            if A_SENS_RES in a:
                t["sens_res"], t["sel_res"] = u(a[A_SENS_RES]), u(a.get(A_SEL_RES, b"\0"))
            for k, n in ((A_NFCID1, "nfcid1"), (A_SENSB_RES, "sensb"), (A_SENSF_RES, "sensf"),
                         (A_ISO15693_UID, "v_uid"), (A_ATS, "ats")):
                if a.get(k):
                    t[n] = a[k]
            if A_ISO15693_DSFID in a:
                t["dsfid"] = a[A_ISO15693_DSFID][0]
            return t
        return None

    def read(self, t):
        if t["proto"] == P_MIFARE and t.get("sel_res", 0) in CLASSIC_SAKS:
            return self.read_classic(t)
        s = Session()
        for attempt in range(6):
            try:
                tag = Tag(self.dev, t["idx"], t["proto"])
            except OSError as e:
                s.add("Ошибка", [("connect", str(e))])
                break

            def step(name):
                if name in s.done or name in s.failed:
                    return False
                s.current = name
                return True

            try:
                s.sections = []
                s.add("Метка", describe_target(t))
                if t["proto"] == P_MIFARE:
                    read_t2t(tag, s, step)
                elif t["proto"] in (P_ISO14443, P_ISO14443_B):
                    read_isodep(tag, s, step, t)
                elif t["proto"] == P_JEWEL and step("jewel"):
                    read_jewel(tag, s, t.get("nfcid1", b""))
                elif t["proto"] == P_FELICA and step("felica"):
                    info = t.get("sensf", b"")
                    msg = tagops.felica_ndef(tag, info[1:9] if len(info) in (17, 19) else info[:8])
                    if msg:
                        s.add("NDEF (Type 3)", ndef_records(msg))
                elif t["proto"] == P_ISO15693:
                    read_iso15693(tag, s, step)
                tag.close()
                return s.sections
            except TagIOError:
                s.failed.add(s.current)
                tag.close()
                t2 = self.poll(1.0)
                if not t2 or uid_of(t2) != uid_of(t):
                    break
                t = t2
            except Exception as e:  # parser bug on odd card data: show what we have
                tag.close()
                s.add("Ошибка разбора", [(type(e).__name__, str(e))])
                return s.sections
        return s.sections

    def read_classic(self, t):
        s = Session()
        s.add("Метка", describe_target(t))
        deadline = time.monotonic() + 60
        for _ in range(240):
            if time.monotonic() > deadline:
                break
            try:
                tag = Tag(self.dev, t["idx"], t["proto"])
            except OSError as e:
                s.add("Ошибка", [("connect", str(e))])
                break
            try:
                classic.read(tag, s, self.dev, t, TagIOError)
            except TagIOError:
                pass
            except Exception as e:
                s.add("Ошибка разбора", [(type(e).__name__, str(e))])
                tag.close()
                break
            finally:
                tag.close()
            st = s.state.get("classic")
            if st and st.done:
                break
            t2 = self.poll(1.0)
            if not t2 or uid_of(t2) != uid_of(t):
                break
            t = t2
        classic.finalize(s)
        return s.sections

    def share(self, commands, cmd):
        from pathlib import Path
        node = Path(f"/sys/class/nfc/nfc{self.dev}/ndef_message")
        uid_node = Path(f"/sys/class/nfc/nfc{self.dev}/ndef_uid")
        if not node.exists():
            emit(event="share", active=False, message="Нужен модуль NCI с поддержкой NDEF · перезагрузите телефон")
            return
        data = tagops.record(cmd["kind"], cmd["text"])
        nfcid1 = (cmd.get("nfcid1") or "").lower()
        if nfcid1 and not uid_node.exists():
            emit(event="share", active=False,
                 message="Нужен модуль NCI с поддержкой UID · перезагрузите телефон")
            return
        self.stop()
        try:
            if uid_node.exists():
                uid_node.write_text(nfcid1 if nfcid1 else "-", encoding="ascii")
            node.write_text(data.hex(), encoding="ascii")
            self.nl.nfc(CMD_START_POLL, [(A_DEV_INDEX, self.dev), (A_TM_PROTOCOLS, 1 << P_ISO14443)])
            text = "Эмуляция NDEF"
            if nfcid1:
                text += " · UID " + nfcid1.upper()
            emit(event="share", active=True, message=text + " · до 60 секунд")
            end = time.monotonic() + 60
            while time.monotonic() < end:
                if commands.receive():
                    break
                select.select([commands.fd], [], [], 0.25)
        finally:
            self.stop()
            node.write_text("-", encoding="ascii")
            if uid_node.exists():
                uid_node.write_text("-", encoding="ascii")
        emit(event="share", active=False, message="Эмуляция завершена")

    def run(self):
        emit(event="status", text="%s: поднесите метку" % self.name,
             protocols=[PROTO_NAMES[p] for p in PROTO_NAMES if self.im & (1 << p)])
        last = None
        commands = tagops.Commands()
        pending = None
        while True:
            if not pending:
                try:
                    pending = commands.receive()
                except ValueError as e:
                    emit(event="write", ok=False, message=str(e))
            if pending and pending["op"] != "write":
                try:
                    if pending["op"] == "share":
                        self.share(commands, pending)
                except BrokenPipeError:
                    raise
                except (OSError, ValueError) as e:
                    emit(event="share", active=False, message=f"Ошибка эмуляции · {e}")
                pending = last = None
                continue
            t = self.poll(0.6)
            if pending and select.select([commands.fd], [], [], 0)[0]:
                raise BrokenPipeError
            if pending and (time.monotonic() - pending["time"] > 12 or
                            (t and (uid_of(t) != pending["uid"] or
                                    t["proto"] != P_MIFARE or t.get("sel_res") != 0))):
                emit(event="write", ok=False, message="Время истекло или поднесена другая метка")
                pending = None
            if not t:
                if last:
                    emit(event="lost")
                    last = None
                continue
            uid = uid_of(t)
            if pending:
                try:
                    tag = Tag(self.dev, t["idx"], t["proto"])
                    try:
                        tagops.write_ntag(tag, uid, pending["kind"], pending["text"])
                    finally:
                        tag.close()
                except (OSError, TagIOError, ValueError) as e:
                    emit(event="write", ok=False, message=f"Запись не подтверждена · {e}")
                else:
                    emit(event="write", ok=True, message="Запись проверена")
                pending = last = None
                continue
            if uid == last:  # same card still in the field: just release it
                try:
                    Tag(self.dev, t["idx"], t["proto"]).close()
                except OSError:
                    self.stop()
                time.sleep(0.3)
                continue
            emit(event="tag", uid=uid, sections=self.read(t))
            last = uid
            time.sleep(0.3)

    def stop(self):
        try:
            self.nl.nfc(CMD_STOP_POLL, [(A_DEV_INDEX, self.dev)])
        except OSError:
            pass


def selftest():
    # NTAG213 GET_VERSION from the datasheet
    assert ul_type_by_version(bytes.fromhex("0004040201000F03")) == "NTAG213"
    assert ul_type_by_version(bytes.fromhex("0004040201001103")) == "NTAG215"
    assert ul_type_by_version(bytes.fromhex("0004030101000B03")) == "Mifare Ultralight 11"
    # NDEF URI "https://example.com" + text "hi" (en)
    msg = bytes.fromhex("91010C5504") + b"example.com" + bytes.fromhex("5101055402656E") + b"hi"
    assert ndef_records(msg) == [("URI", "https://example.com"), ("Текст [en]", "hi")], ndef_records(msg)
    assert t2t_ndef(bytes.fromhex("0103A00C34") + bytes([3, len(msg)]) + msg + b"\xFE") == msg
    fci = bytes.fromhex("6F23840E325041592E5359532E4444463031A511BF0C0E610C4F07A0000000031010870101")
    t = tlv(fci)
    assert ("84", b"2PAY.SYS.DDF01") in t and ("4F", bytes.fromhex("A0000000031010")) in t, t
    # read path against a fake NTAG213 holding the message above
    mem = bytes.fromhex("04A1B2C3 D4E5F680 9A480000 E1101200") + bytes([3, len(msg)]) + msg + b"\xFE"
    mem += bytes(45 * 4 - len(mem))

    class FakeTag:
        def tx(self, c):
            if c == b"\x60":
                return bytes.fromhex("0004040201000F03")
            return mem[c[1] * 4:c[1] * 4 + 16].ljust(16, b"\0")
    s = Session()
    read_t2t(FakeTag(), s, lambda n: True)
    titles = {x["title"]: x for x in s.sections}
    assert titles["MIFARE Ultralight / NTAG"]["rows"][0] == ("Тип", "NTAG213"), titles
    assert titles["NDEF"]["rows"][0] == ("URI", "https://example.com")
    assert titles["Дамп страниц"]["mono"].count("\n") == 44
    if "-v" in sys.argv:
        tgt = {"proto": P_MIFARE, "nfcid1": mem[:3] + mem[4:8], "sens_res": 0x44, "sel_res": 0}
        print(json.dumps({"event": "tag", "sections": [{"title": "Метка", "rows": describe_target(tgt)}]
                          + s.sections}, ensure_ascii=False))
    assert emv_suffix({"5A": bytes.fromhex("123456789012345f")}) == "•••• 2345"
    assert emv_suffix({"57": bytes.fromhex("1234567890123456d012")}) == "•••• 3456"
    assert emv_suffix({}) is None
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--selftest"]:
        selftest(); sys.exit()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    r = Reader()
    try:
        r.run()
    except (BrokenPipeError, KeyboardInterrupt, SystemExit):
        pass
    finally:
        r.stop()
