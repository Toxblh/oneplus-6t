# SPDX-License-Identifier: GPL-3.0-or-later
"""NDEF operations. No raw transceive commands are accepted from clients."""
import json
import os
import select
import time

# GET_VERSION storage byte -> (CC size in 8-byte units, dynamic lock page)
NTAG = {0x0f: (18, 40), 0x11: (62, 130), 0x13: (109, 226)}


def record(kind, text):
    if not isinstance(text, str) or not text.strip() or "\0" in text:
        raise ValueError("Введите текст или адрес")
    if kind == "uri":
        if not text.startswith(("https://", "http://")) or any(c.isspace() for c in text):
            raise ValueError("Нужен адрес HTTP или HTTPS")
        scheme, rest = text.split("://", 1)
        if not rest:
            raise ValueError("Не указан адрес")
        typ, payload = b"U", bytes([4 if scheme == "https" else 3]) + rest.encode()
    elif kind == "text":
        typ, payload = b"T", b"\x02ru" + text.encode()
    else:
        raise ValueError("Неизвестный тип NDEF")
    if len(payload) > 850:
        raise ValueError("Сообщение слишком длинное")
    if len(payload) <= 255:
        return bytes([0xd1, 1, len(payload)]) + typ + payload
    return b"\xc1\x01" + len(payload).to_bytes(4, "big") + typ + payload


def replaceable(area):
    if not any(area):
        return
    if area[0] != 3:
        raise ValueError("Обнаружены другие данные или служебные TLV")
    end = 2 + area[1] if area[1] != 255 else 4 + int.from_bytes(area[2:4], "big")
    if end > len(area) or area[end:].removeprefix(b"\xfe").strip(b"\0"):
        raise ValueError("Некорректная длина или дополнительные данные")


def write_ntag(tag, uid, kind, text):
    msg = record(kind, text)
    version = tag.tx(b"\x60")
    if (len(version) != 8 or version[:6] != bytes.fromhex("000404020100")
            or version[7] != 3 or version[6] not in NTAG):
        raise ValueError("Поддерживается запись на NTAG213/215/216")
    units, lock = NTAG[version[6]]

    def read(page):
        data = tag.tx(bytes([0x30, page]))
        if len(data) != 16:
            raise ValueError("Неполный ответ при чтении")
        return data

    header = read(0)
    if (header[:3] + header[4:8]).hex() != uid:
        raise ValueError("Метка сменилась")
    config = read(lock)
    if (header[10:12] != bytes(2) or header[12:] != bytes([0xe1, 0x10, units, 0])
            or any(config[:3]) or config[7] != 255):
        raise ValueError("Память защищена или разметка не поддерживается")
    length = bytes([len(msg)]) if len(msg) < 255 else b"\xff" + len(msg).to_bytes(2, "big")
    data = b"\x03" + length + msg + b"\xfe"
    size = units * 8
    if len(data) > size:
        raise ValueError(f"Нужно {len(data)} байт, доступно {size}")

    def contents():
        return b"".join(read(p) for p in range(4, 4 + size // 4, 4))[:size]

    old = contents()
    replaceable(old)
    new = data.ljust(size, b"\0")

    def put(offset, block):
        if tag.tx(bytes([0xa2, 4 + offset // 4]) + block) != b"\x0a":
            raise ValueError("Метка не подтвердила запись")

    if old != new:
        # Commit the length last so a partial message cannot be interpreted.
        put(0, b"\x03\x00\xfe\x00")
        for pos in range(4, size, 4):
            if old[pos:pos+4] != new[pos:pos+4]:
                put(pos, new[pos:pos+4])
        put(0, new[:4])
    if contents() != new:
        raise ValueError("Записанные данные не совпали при проверке")


class Commands:
    def __init__(self):
        self.buf = b""
        self.fd = 0 if self.is_socket() else None

    @staticmethod
    def is_socket():
        import stat
        return stat.S_ISSOCK(os.fstat(0).st_mode)

    def receive(self):
        if self.fd is None:
            return
        while b"\n" not in self.buf:
            if not select.select([self.fd], [], [], 0)[0]:
                return
            chunk = os.read(self.fd, 4096)
            if not chunk or len(self.buf) + len(chunk) > 8192:
                raise BrokenPipeError
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        try:
            cmd = json.loads(line)
            if isinstance(cmd, dict) and cmd.get("op") == "stop":
                return cmd
            if isinstance(cmd, dict) and isinstance(cmd.get("time"), (float, int)) \
                    and abs(time.monotonic() - cmd["time"]) < 8:
                if cmd.get("op") == "share":
                    nfcid1 = cmd.get("nfcid1") or ""
                    if (not isinstance(nfcid1, str) or
                            (nfcid1 and (len(nfcid1) not in (8, 14, 20) or
                                         any(c not in "0123456789abcdefABCDEF" for c in nfcid1)))):
                        raise ValueError("Неверный UID для эмуляции")
                    record(cmd.get("kind"), cmd.get("text"))
                    return cmd
                if (cmd.get("op") == "write" and isinstance(cmd.get("uid"), str)
                        and len(cmd["uid"]) == 14):
                    record(cmd.get("kind"), cmd.get("text"))
                    return cmd
        except (ValueError, RecursionError, OverflowError):
            pass
        raise ValueError("Недействительный или просроченный запрос")


def felica_ndef(tag, idm):
    """NFC Forum Type 3, read public NDEF service 000B."""
    if len(idm) != 8:
        return

    def block(index):
        elem = bytes([0x80, index]) if index < 256 else b"\0" + index.to_bytes(2, "little")
        cmd = b"\x06" + idm + b"\x01\x0b\0\x01" + elem
        reply = tag.tx(bytes([len(cmd)+1]) + cmd)
        if (len(reply) != 29 or reply[:10] != b"\x1d\x07" + idm or
                reply[10:13] != b"\x00\x00\x01"):
            return None
        return reply[13:]

    attr = block(0)
    if not attr or sum(attr[:14]) != int.from_bytes(attr[14:], "big") or attr[9]:
        return
    length = int.from_bytes(attr[11:14], "big")
    if not 0 < length <= min(4096, int.from_bytes(attr[3:5], "big") * 16):
        return
    buf = bytearray()
    while len(buf) < length:
        value = block(1 + len(buf) // 16)
        if not value:
            return
        buf.extend(value)
    return bytes(buf[:length])
