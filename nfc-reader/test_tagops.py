import json
import tempfile
import time
import unittest
from unittest.mock import Mock
import dumps
import nfcd
import tagops


class Tag:
    uid = "04010203040506"

    def __init__(self, size=15):
        units, lock = tagops.NTAG[size]
        self.version = bytes.fromhex("000404020100") + bytes([size, 3])
        self.mem = bytearray((lock + 5) * 4)
        self.mem[:16] = bytes.fromhex("040102000304050600000000e110") + bytes([units, 0])
        self.mem[lock*4+7] = 255
        self.writes = []

    def tx(self, cmd):
        if cmd == b"\x60":
            return self.version
        i = cmd[1] * 4
        if cmd[0] == 0x30:
            return bytes(self.mem[i:i+16]).ljust(16, b"\0")
        assert cmd[0] == 0xa2 and len(cmd) == 6
        self.writes.append(cmd[1])
        self.mem[i:i+4] = cmd[2:]
        return b"\x0a"


class Tests(unittest.TestCase):
    def test_write(self):
        for size in tagops.NTAG:
            tag = Tag(size)
            text = "пример" * (5 if size == 15 else 30)
            tagops.write_ntag(tag, tag.uid, "text", text)
            self.assertEqual(nfcd.ndef_records(nfcd.t2t_ndef(tag.mem[16:]))[0][1], text)
            self.assertEqual(tag.writes[0], 4)
            self.assertEqual(tag.writes[-1], 4)
            self.assertLess(max(tag.writes), tagops.NTAG[size][1])
            tagops.write_ntag(tag, tag.uid, "uri", "https://test.example")
            self.assertEqual(nfcd.ndef_records(nfcd.t2t_ndef(tag.mem[16:])), [("URI", "https://test.example")])

    def test_reject(self):
        for offset in (0, 10, 14, 15, 16, 160, 167):
            tag = Tag()
            tag.mem[offset] ^= 1
            with self.assertRaises(ValueError):
                tagops.write_ntag(tag, tag.uid, "text", "abc")
            self.assertFalse(tag.writes)
        tag = Tag()
        with self.assertRaises(ValueError):
            tagops.write_ntag(tag, tag.uid, "text", "a"*143)
        self.assertFalse(tag.writes)

    def test_felica(self):
        msg = tagops.record("text", "abc")
        attr = bytearray(14)
        attr[4] = 1
        attr[13] = len(msg)
        idm = bytes(range(8))
        prefix = b"\x1d\x07" + idm + bytes([0, 0, 1])
        tag = Mock()
        tag.tx.side_effect = [prefix + attr + sum(attr).to_bytes(2, "big"), prefix + msg.ljust(16, b"\0")]
        self.assertEqual(tagops.felica_ndef(tag, idm), msg)

    def test_export(self):
        tag = Tag()
        tagops.write_ntag(tag, tag.uid, "text", "метка")
        s = nfcd.Session()
        s.add("Метка", [("UID", tag.uid), ("SAK", "00"), ("ATQA", "0044")])
        nfcd.read_t2t(tag, s, lambda _: True)
        with tempfile.TemporaryDirectory() as folder:
            file = dumps.save(folder, s.sections, "../проверка", True)
            self.assertEqual(list(dumps.library(folder))[0].name, file.split("/")[-1])
            saved = dumps.load(file)
            self.assertEqual(saved[1]["rows"][0][1], "метка")
            self.assertEqual(dumps.to_flipper(saved), dumps.to_flipper(s.sections))

    def test_classic(self):
        sections = [{"title": "Метка", "rows": [("UID", "11223344"), ("SAK", "08"), ("ATQA", "0004")]},
                    {"title": "Дамп", "blocks": {"1": "00"*16}}]
        data = dumps.to_flipper(sections)
        self.assertIn("Block 63: ??", data)
        self.assertIn("Block 1: 00", data)
        self.assertEqual(dumps.to_flipper(dumps.flipper(data)), data)

    def test_type1(self):
        uid = bytes.fromhex("01020304")
        msg = tagops.record("text", "Topaz")
        memory = uid + bytes(4) + bytes.fromhex("e1100e0003") + bytes([len(msg)]) + msg
        tag = Mock()
        tag.tx.return_value = bytes([17, 0]) + memory.ljust(120, b"\0")
        s = nfcd.Session()
        nfcd.read_jewel(tag, s, uid)
        self.assertEqual(s.sections[-1]["rows"][0][1], "Topaz")

    def test_type4(self):
        msg = tagops.record("text", "пример")
        ok = b"\x90\0"
        cc = bytes.fromhex("000f2000f000f00406e104040000ff")
        tag = Mock()
        tag.tx.side_effect = [ok, ok, cc + ok, ok, len(msg).to_bytes(2, "big") + ok, msg + ok]
        s = nfcd.Session()
        nfcd.read_type4(tag, s)
        self.assertEqual(s.sections[-1]["rows"][0][1], "пример")

    def test_type5(self):
        msg = tagops.record("text", "NFC-V")
        data = bytes.fromhex("e1400f0003") + bytes([len(msg)]) + msg
        tag = Mock()
        tag.tx.side_effect = [bytes(10), b"\0" + data, b"\x01"]
        s = nfcd.Session()
        nfcd.read_iso15693(tag, s, lambda _: True)
        self.assertEqual(s.sections[1]["rows"][0][1], "NFC-V")

    def test_trips(self):
        for fmt, offset, variant, width in ((6, 197, 0, 10), (8, 168, 0, 8), (10, 128, 0, 8),
                                            (12, 166, 0, 10), (13, 166, 0, 10), (14, 167, 2, 10),
                                            (14, 169, 4, 10), (14, 182, 6, 7)):
            header = (0x117 << 118) | (fmt << 72) | (variant << 67)
            body = 17 << (256 - offset - width)
            result = next(dumps.troika({28: header.to_bytes(16, "big").hex(),
                                       29: body.to_bytes(16, "big").hex()}))
            self.assertEqual(result["rows"][-1][1], "17")

    def test_public_desfire(self):
        ok = b"\x91\x00"
        tag = Mock()
        tag.tx.side_effect = [ok, b"\x01\x02" + ok, bytes.fromhex("0000ffe0030000") + ok,
                              b"abc" + ok, bytes.fromhex("0000ff10030000") + ok]
        s = nfcd.Session()
        nfcd.desfire_files(tag, s, b"\x01\x02\x03")
        self.assertIn("61 62 63", s.sections[0]["mono"])
        self.assertEqual([entry.args[0][1] for entry in tag.tx.call_args_list],
                         [0x5a, 0x6f, 0xf5, 0xbd, 0xf5])

    def _command(self, cmd):
        c = object.__new__(tagops.Commands)
        c.buf = (json.dumps(cmd) + "\n").encode()
        c.fd = 0
        return c.receive()

    def test_share_uid(self):
        now = time.monotonic()
        cmd = {"op": "share", "kind": "text", "text": "NFC", "time": now,
               "nfcid1": "7337c94a"}
        self.assertEqual(self._command(cmd)["nfcid1"], "7337c94a")
        for bad in ("1234", "zzzzzzzz", "1234567890123456789012"):
            cmd = {"op": "share", "kind": "text", "text": "NFC", "time": now,
                   "nfcid1": bad}
            with self.assertRaises(ValueError):
                self._command(cmd)
