import tempfile
import unittest
from pathlib import Path
import dumps


class TestDumps(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            sections = [{"title": "Метка", "mono": "00: FF"}]
            path = Path(dumps.save(folder, sections))
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(dumps.load(path), sections)

    def test_wallet(self):
        for variant, shift in [(1, 41), (3, 46), (5, 70)]:
            header = (0x117 << 118) | (1234567890 << 76) | (14 << 72) | (variant << 67)
            first = header.to_bytes(16, "big").hex(" ")
            second = (39905 << shift).to_bytes(16, "big").hex(" ")
            data = "Filetype: Flipper NFC device\nDevice type: Mifare Classic\nBlock 32: " + first
            self.assertEqual(len(dumps.flipper(data)[1]["rows"]), 2)
            rows = dumps.flipper(data + "\nBlock 33: " + second)[1]["rows"]
            self.assertEqual(rows[0][1], "1234567890")
            self.assertEqual(rows[-1][1], "399,05 ₽")

    def test_ntag(self):
        data = "Device type: NTAG/Ultralight\nPage 4: 03 06 D1 01\nPage 5: 02 55 04 61"
        self.assertEqual(dumps.flipper(data)[1]["rows"][0][1], "https://a")
        with self.assertRaises(ValueError):
            dumps.flipper(data[:-2])

    @unittest.skipUnless((Path(dumps.__file__).parent / "flipper/mosgortrans").exists(), "make -C flipper")
    def test_native_transport(self):
        header = (0x117 << 118) | (14 << 72) | (5 << 67) | (60 << 54)
        body = (12345 << 70) | (321 << 54)
        block = {32: header.to_bytes(16, "big").hex(), 33: body.to_bytes(16, "big").hex()}
        rows = dict(next(dumps.troika(block))["rows"])
        self.assertEqual(rows["Валидатор"], "00321")
        self.assertEqual(rows["Использовать до"], "01.03.2019")
        self.assertEqual(rows["Баланс на момент дампа"], "123,45 ₽")
