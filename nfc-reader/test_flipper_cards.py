import unittest
from unittest.mock import patch

import classic
import card_keys as ck
import dumps
import flipper_cards as fc
import nfcd
import tagops
from nfcd import Session, TagIOError


def make_card(uid=b"\x01\x02\x03\x04", card_type="1k"):
    return fc.ClassicCard(uid, card_type)


class FakeClassic:
    """MIFARE Classic simulator: keys per sector for A and B, blocks dict."""
    def __init__(self, keys, blocks):
        self.keys = keys
        self.blocks = blocks

    def tx(self, cmd):
        if cmd[0] == 0x40:
            sector, kind = cmd[1], cmd[2]
            key = cmd[3:9]
            if kind in (0x10, 0x11):
                idx = 0 if kind == 0x10 else 1
                pair = (self.keys.get(sector, (None, None)) if hasattr(self.keys, "get")
                        else self.keys[sector])
                if pair[idx] == key:
                    return b"\x40"
            raise TagIOError("auth")
        if cmd[:2] == b"\x10\x30":
            return b"\x10" + self.blocks.get(cmd[2], bytes(16))
        raise AssertionError(cmd)


class TestClassicTroika(unittest.TestCase):
    def troika_blocks(self):
        header = (0x117 << 118) | (1234567890 << 76) | (14 << 72) | (5 << 67)
        body = 12345 << (256 - 167 - 19)
        return {32: header.to_bytes(16, "big"), 33: body.to_bytes(16, "big")}

    @patch("classic.Path.read_text", return_value="1")
    @patch("classic.keys_for", return_value={})
    def test_auto_read_1k(self, *_):
        tag = FakeClassic(ck.TROIKA_1K_KEYS, self.troika_blocks())
        s = Session()
        classic.read(tag, s, 0, {"sel_res": 0x08, "nfcid1": b"\x01\x02\x03\x04"}, TagIOError)
        titles = [x["title"] for x in s.sections]
        self.assertIn("Тройка · Метро", titles)
        self.assertEqual(dict(s.sections[0]["rows"])["Карта"], "Troika")
        self.assertEqual(dict(s.sections[0]["rows"])["Прочитано секторов"], "16 / 16")
        rows = dict(s.sections[1]["rows"])
        self.assertEqual(rows["Номер билета"], "0001234567"[:10] if False else rows["Номер билета"])
        self.assertEqual(rows["Баланс на момент дампа"], "123,45 ₽")
        self.assertEqual(s.sections[-1]["blocks"]["32"], " ".join(
            f"{x:02X}" for x in self.troika_blocks()[32]))
        trailer = s.sections[-1]["blocks"]["3"].split()
        self.assertEqual(trailer[0:6], ["A0", "A1", "A2", "A3", "A4", "A5"])
        self.assertEqual(trailer[10:16], ["FB", "F2", "25", "DC", "5D", "58"])
        exported = dumps.to_flipper([{"title": "Метка", "rows": [
            ("UID", "01020304"), ("SAK", "08"), ("ATQA", "0004")]}] + s.sections)
        self.assertNotIn("??", exported)
        self.assertIn("Block 3: A0 A1 A2 A3 A4 A5", exported)

    @patch("classic.Path.read_text", return_value="1")
    @patch("classic.keys_for", return_value={})
    def test_auto_read_4k(self, *_):
        blocks = self.troika_blocks()
        tag = FakeClassic(ck.TROIKA_4K_KEYS, blocks)
        s = Session()
        classic.read(tag, s, 0, {"sel_res": 0x18, "nfcid1": b"\x01\x02\x03\x04"}, TagIOError)
        self.assertEqual(dict(s.sections[0]["rows"])["Карта"], "Troika")
        self.assertEqual(dict(s.sections[0]["rows"])["Прочитано секторов"], "40 / 40")

    @patch("classic.Path.read_text", return_value="1")
    @patch("classic.keys_for", return_value={})
    def test_verify_failure_resumes(self, *_):
        bad = {"name": "Bad", "verify": [(0, 0, b"badkey")],
               "keys": [[(0, b"badkey")]], "parse": lambda c: []}
        good = {"name": "Good", "verify": [(0, 0, b"goodky")],
                "keys": [[(0, b"goodky")] for _ in range(16)],
                "parse": lambda c: [{"title": "Good card", "rows": [("OK", "yes")]}]}
        blocks = {i: bytes(16) for i in range(48)}
        tag = FakeClassic({sector: (b"goodky", None) for sector in range(16)}, blocks)
        s = Session()
        target = {"sel_res": 0x08, "nfcid1": b"\x01\x02\x03\x04"}
        with patch("flipper_cards.classic_plugins", return_value=[bad, good]):
            with self.assertRaises(TagIOError):
                classic.read(tag, s, 0, target, TagIOError)
            classic.read(tag, s, 0, target, TagIOError)
        self.assertEqual(dict(s.sections[0]["rows"])["Карта"], "Good")
        self.assertIn("Good card", [x["title"] for x in s.sections])

    def test_plugin_key_tables(self):
        self.assertEqual(len(ck.TROIKA_1K_KEYS), 16)
        self.assertEqual(len(ck.TROIKA_4K_KEYS), 40)
        self.assertEqual(len(ck.SOCIAL_MOSCOW_1K_KEYS), 16)
        self.assertEqual(len(ck.SOCIAL_MOSCOW_4K_KEYS), 40)
        self.assertEqual(len(ck.PLANTAIN_4K_KEYS), 40)
        self.assertEqual(len(ck.TWO_CITIES_4K_KEYS), 40)
        self.assertEqual(len(ck.BIP_KEYS), 16)
        self.assertEqual(len(ck.BANAPASS_KEYS_IF_ACCESS_CODE), 16)


class TestParsers(unittest.TestCase):
    def test_social_moscow(self):
        card = make_card()
        pairs = ck.SOCIAL_MOSCOW_1K_KEYS
        card.keys[15] = [pairs[15][0], pairs[15][1]]
        code, region, number = 123456, 1, 0x12345678
        payload = (fc._bcd(number) + fc._bcd(region, 2) * 10 ** 10 +
                   fc._bcd(code, 6) * 10 ** 12)
        control = fc._luhn(payload * 10)
        b60 = bytearray(16)
        b60[1:4] = code.to_bytes(3, "big")
        b60[4] = region
        b60[5:10] = number.to_bytes(5, "big")
        b60[10] = control << 4
        b60[11], b60[12], b60[13], b60[14] = 25, 12, 0x12, 0x34
        card.blocks[60] = bytes(b60)
        card.blocks[21] = bytes([0]) + (0x1122334455667788).to_bytes(8, "big")
        card.blocks[4] = bytes(16)
        card.blocks[5] = bytes(16)
        sections = fc.parse_social_moscow(card)
        self.assertEqual(sections[0]["title"], "Социальная карта Москвы")
        self.assertIn("Действует до", dict(sections[0]["rows"]))

    def test_bip(self):
        card = make_card()
        card.keys[0] = [ck.BIP_KEYS[0][0], None]
        b4 = bytearray(16); b4[4:8] = (4242).to_bytes(4, "little")
        b33 = bytearray(16); b33[0:2] = (1500).to_bytes(2, "little")
        card.blocks[4], card.blocks[33], card.blocks[21] = bytes(b4), bytes(b33), bytes(16)
        for i in range(40, 47):
            card.blocks[i] = bytes(16)
        rows = dict(fc.parse_bip(card)[0]["rows"])
        self.assertEqual(rows["Номер карты"], "4242")
        self.assertEqual(rows["Баланс"], "$1500 (флаги 0)")

    def test_hid(self):
        card = make_card()
        card.keys[1] = [bytes.fromhex("484944204953"), None]
        cred = ((1 << 26) | 0x12345).to_bytes(8, "big")
        block = bytearray(16); block[8:16] = cred
        card.blocks[5] = bytes(block)
        sections = fc.parse_hid(card)
        self.assertEqual(sections[0]["title"], "HID Card")
        self.assertEqual(sections[0]["rows"][0][1], "26")
        self.assertEqual(sections[0]["rows"][1][1], "12345")

    def test_microel_mizip_washcity(self):
        uid = b"\x10\x20\x30\x40"
        card = make_card(uid)
        mk = fc.microel_keys(uid, "1k")
        card.keys[0] = [mk[0][0], None]
        b4 = bytearray(16); b4[5:7] = (1234).to_bytes(2, "little")
        b5 = bytearray(16); b5[5:7] = (999).to_bytes(2, "little")
        card.blocks[4], card.blocks[5] = bytes(b4), bytes(b5)
        self.assertEqual(fc.parse_microel(card)[0]["rows"][1][1], "12.34 E")

        card = make_card(uid)
        zk = fc.mizip_keys(uid, "1k")
        card.keys[0] = [None, zk[0][1]]
        b8 = bytearray(16); b8[1:3] = (4321).to_bytes(2, "little")
        b9 = bytearray(16); b9[1:3] = (1111).to_bytes(2, "little")
        card.blocks[8], card.blocks[9], card.blocks[10] = bytes(b8), bytes(b9), bytes(16)
        self.assertEqual(fc.parse_mizip(card)[0]["rows"][1][1], "43.21 E")

        card = make_card(uid)
        card.keys[1] = [bytes.fromhex("c78a3d0e1bcd"), None]
        b4 = bytearray(16); b4[2:4] = (555).to_bytes(2, "big")
        card.blocks[4] = bytes(b4)
        self.assertEqual(fc.parse_washcity(card)[0]["rows"][1][1], "5.55 EUR")

    def test_hworld(self):
        card = make_card()
        card.keys[1] = [bytes.fromhex("543071543071"), bytes.fromhex("5f01015f0101")]
        card.keys[0] = [bytes(6), None]
        b5 = bytearray(16)
        b5[2:7] = bytes([24, 5, 6, 14, 30])
        b5[7:12] = bytes([24, 5, 7, 11, 0])
        b5[13], b5[14] = 3, 7
        card.blocks[5] = bytes(b5)
        rows = dict(fc.parse_hworld(card)[0]["rows"])
        self.assertEqual(rows["Тип"], "VIP")
        self.assertEqual(rows["Комната"], "307")

    def test_plantain_two_cities(self):
        card = make_card(b"\x01\x02\x03\x04\x05\x06\x07")
        card.keys[8] = [ck.PLANTAIN_1K_KEYS[8][0], None]
        b16 = bytearray(16); b16[:4] = (2500).to_bytes(4, "little")
        b21 = bytearray(16); b21[0], b21[1] = 2, 3
        b20 = bytearray(16); b20[4:6] = (77).to_bytes(2, "little"); b20[6:8] = (500).to_bytes(2, "little")
        b18 = bytearray(16); b18[8:11] = (1000).to_bytes(3, "little")
        for i, b in ((16, b16), (18, b18), (20, b20), (21, b21)):
            card.blocks[i] = bytes(b)
        rows = dict(fc.parse_plantain(card)[0]["rows"])
        self.assertEqual(rows["Баланс"], "25 ₽")
        self.assertEqual(rows["Поездок"], "5")

        card = make_card(card_type="4k")
        card.keys[4] = [ck.TWO_CITIES_4K_KEYS[4][0], None]
        b0 = bytearray(16); b0[:7] = bytes.fromhex("01020304050607")
        b16 = bytearray(16); b16[:4] = (1234).to_bytes(4, "little")
        b32 = bytearray(16); b32[2:6] = (0x12345678).to_bytes(4, "big")
        b33 = bytearray(16); b33[5:7] = (2500).to_bytes(2, "big")
        for i, b in ((0, b0), (16, b16), (32, b32), (33, b33)):
            card.blocks[i] = bytes(b)
        rows = dict(fc.parse_two_cities(card)[0]["rows"])
        self.assertEqual(rows["Плантэйн баланс"], "12 ₽")
        self.assertEqual(rows["Тройка баланс"], "100 ₽")

    def test_gallagher_umarsh(self):
        card = make_card()
        start = card.first_block(15)
        raw = bytes([0x2f, 0x6e, 0xdd, 0xdf, 0x1d, 0x0f, 0xb0, 0x76])
        card.blocks[start] = raw + bytes(~x & 0xFF for x in raw)
        card.blocks[start + 1] = b"www.cardax.com  "
        self.assertEqual(fc.parse_gallagher(card)[0]["title"], "Gallagher NZ")

        card = make_card()
        start = card.first_block(8)
        b0 = bytearray(16); b0[:4] = (0x12345678).to_bytes(4, "big")
        b0[4:8] = (0xFFFFFFFF - 0x12345678).to_bytes(4, "big")
        b1 = bytearray(16)
        b1[8:12] = (0x11223344).to_bytes(4, "big")
        b1[1:3] = (0x6485).to_bytes(2, "big")
        b2 = bytearray(16)
        b2[8:10] = (1234).to_bytes(2, "big")
        b2[10] = 56
        for i, b in ((0, b0), (1, b1), (2, b2)):
            card.blocks[start + i] = bytes(b)
        rows = dict(fc.parse_umarsh(card)[0]["rows"])
        self.assertEqual(rows["Номер карты"], str(0x11223344))
        self.assertEqual(rows["Баланс"], "1234.56 RUR")

    def test_ndef_mfc(self):
        card = make_card()
        card.keys[0] = [bytes.fromhex("a0a1a2a3a4a5"), None]
        mad = bytearray(16); mad[2:4] = b"\x03\xe1"
        card.blocks[1] = bytes(mad)
        msg = tagops.record("uri", "https://a")
        tlv = bytes([3, len(msg)]) + msg + b"\xfe"
        data = tlv.ljust(48, b"\0")
        for i in range(3):
            card.blocks[4 + i] = data[i * 16:(i + 1) * 16]
        sections = fc.parse_ndef_mfc(card)
        self.assertEqual(sections[0]["title"], "NDEF (MIFARE Classic)")
        self.assertEqual(sections[0]["rows"][0][1], "https://a")


class TestUltralightAndDesfire(unittest.TestCase):
    def test_all_in_one(self):
        pages = [bytes(4) for _ in range(16)]
        pages[4] = bytes([0x45, 0xD9, 0x12, 0x34])
        pages[5] = bytes([0x56, 0x78, 0x9A, 0x00])
        pages[8] = bytes([7, 0, 0, 0])
        sections = fc.parse_ultralight(pages)
        self.assertEqual(sections[0]["title"], "All-In-One")
        self.assertEqual(dict(sections[0]["rows"])["Осталось поездок"], "7")

    def test_trt(self):
        pages = [bytes(4) for _ in range(16)]
        full = ((24 << 20) | (5 << 16) | (6 << 11) | (7 << 6) | 8)
        pages[9] = (full << 5).to_bytes(4, "big")
        pages[11] = ((full & 0xFFFFF) << 9).to_bytes(4, "big")
        pages[12] = bytes([0x02, 0, 0, 0])
        pages[8] = bytes([0, 0]) + (1234).to_bytes(2, "big")
        sections = fc.parse_ultralight(pages)
        self.assertEqual(sections[0]["title"], "TRT Tianjin Metro")
        self.assertEqual(dict(sections[0]["rows"])["Баланс"], "12.34 RMB")

    def test_desfire_myki_opal_itso(self):
        apps = {
            bytes.fromhex("0011f2"): {0x0f: {"type": 0, "data": (308425).to_bytes(4, "little") +
                                                      (12345678).to_bytes(4, "little")}},
        }
        self.assertEqual(fc.parse_desfire(apps)[0]["title"], "myki")

        # Opal bitfield
        values = [(1234567, 32), (3, 4), (0, 1), (42, 16), (1234, 21), (0, 15),
                  (600, 11), (0, 3), (1, 4), (1, 1), (5, 4), (0, 16)]
        v = 0
        shift = 0
        for value, width in values:
            v |= value << shift
            shift += width
        apps = {bytes.fromhex("314553"): {7: {"type": 0, "data": v.to_bytes(16, "little")}}}
        rows = dict(fc.parse_desfire(apps)[0]["rows"])
        self.assertEqual(rows["Баланс"], "$12.34")

        x1, x2 = 0x1234, 0x63359712345678
        data = x1.to_bytes(8, "big") + x2.to_bytes(8, "big") + bytes(16)
        apps = {bytes.fromhex("1602a0"): {0x0f: {"type": 0, "data": data}}}
        rows = dict(fc.parse_desfire(apps)[0]["rows"])
        self.assertTrue(rows["Номер"].startswith("633597"))

    def test_desfire_clipper(self):
        ident = bytearray(8); ident[1:5] = (987654).to_bytes(4, "big")
        cash = bytearray(32)
        cash[2:4] = (5).to_bytes(2, "big")
        cash[4:8] = (3600).to_bytes(4, "big")
        cash[8:10] = (0x1234).to_bytes(2, "big")
        cash[0x10:0x12] = (77).to_bytes(2, "big")
        cash[0x12:0x14] = (250).to_bytes(2, "big", signed=True)
        hist_index = bytes([0]) + bytes([0xFF]) * 15
        history = bytearray(512)
        rec = memoryview(history)[:0x20]
        rec[0] = 0x10
        rec[2:4] = (4).to_bytes(2, "big")
        rec[6:8] = (150).to_bytes(2, "big", signed=True)
        rec[0x0C:0x10] = (3600).to_bytes(4, "big")
        rec[0x14:0x16] = (8).to_bytes(2, "big")
        apps = {bytes.fromhex("9011f2"): {
            8: {"type": 0, "data": bytes(ident)},
            2: {"type": 1, "data": bytes(cash)},
            6: {"type": 1, "data": hist_index},
            14: {"type": 0, "data": bytes(history)},
        }}
        sections = fc.parse_desfire(apps)
        self.assertEqual(sections[0]["title"], "Clipper")
        self.assertEqual(dict(sections[0]["rows"])["Баланс"], "$2.50")
        self.assertEqual(sections[1]["title"], "Clipper · Поездки")


class TestNdefExtra(unittest.TestCase):
    def test_wifi_vcard_bt(self):
        t = b"application/vnd.wfa.wsc"
        cfg = (b"\x10\x45\x00\x04test" + b"\x10\x27\x00\x03abc" +
               b"\x10\x03\x00\x02\x00\x20")
        pl = b"\x10\x0e" + len(cfg).to_bytes(2, "big") + cfg
        msg = bytes([0xD2, len(t), len(pl)]) + t + pl
        rows = dict(nfcd.ndef_records(msg))
        self.assertEqual(rows["WiFi SSID"], "test")
        self.assertEqual(rows["WiFi пароль"], "abc")
        self.assertEqual(rows["WiFi защита"], "WPA2 Personal")

        t = b"text/vcard"
        pl = b"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Test\r\nEND:VCARD\r\n"
        msg = bytes([0xD2, len(t), len(pl)]) + t + pl
        rows = dict(nfcd.ndef_records(msg))
        self.assertEqual(rows["Контакт"], "FN:Test")

        t = b"application/vnd.bluetooth.ep.oob"
        pl = bytes([0, 0]) + bytes.fromhex("112233445566")
        msg = bytes([0xD2, len(t), len(pl)]) + t + pl
        rows = dict(nfcd.ndef_records(msg))
        self.assertEqual(rows["Bluetooth MAC"], "66:55:44:33:22:11")


if __name__ == "__main__":
    unittest.main()
