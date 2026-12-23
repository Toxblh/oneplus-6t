import unittest
from unittest.mock import Mock, patch

import classic
from nfcd import Session, TagIOError


class TestClassic(unittest.TestCase):
    def setUp(self):
        self.s = Session()
        self.tag = Mock()
        self.target = {"sel_res": 0x18, "nfcid1": bytes.fromhex("01020304")}

    def read(self):
        classic.read(self.tag, self.s, 0, self.target, TagIOError)

    def test_no_interface(self):
        with patch("classic.Path.read_text", side_effect=FileNotFoundError):
            self.read()
        self.tag.tx.assert_not_called()

    def test_invalid_keys(self):
        for data in ({"40": "123456789abc"}, {"8": "short"}, {"8": 3}, []):
            with self.assertRaises(ValueError):
                classic.parse_keys(data)

    @patch("classic.Path.read_text", return_value="1\n")
    @patch("classic.keys_for", return_value={8: bytes(6), 39: bytes(6)})
    def test_wallet_and_4k(self, *_):
        header = (0x117 << 118) | (1234567890 << 76) | (14 << 72) | (5 << 67)
        blocks = {32: header, 33: 12345 << 70}

        def tx(command):
            if command[0] == 0x40:
                return b"\x40"
            self.assertEqual(command[:2], b"\x10\x30")
            return b"\x10" + blocks.get(command[2], 0).to_bytes(16, "big")

        self.tag.tx.side_effect = tx
        self.read()
        self.assertIn(("Баланс на момент дампа", "123,45 ₽"), self.s.sections[1]["rows"])
        self.assertEqual([c.args[0][2] for c in self.tag.tx.call_args_list
                          if c.args[0][0] == 16], [32, 33, 34, *range(240, 255)])

    @patch("classic.Path.read_text", return_value="1")
    @patch("classic.keys_for", return_value={8: bytes(6)})
    def test_partial(self, *_):
        self.tag.tx.side_effect = [b"\x40", b"\x10" + bytes(16), TagIOError("lost")]
        self.read()
        self.assertIn("32:", self.s.sections[-1]["mono"])
        self.assertNotIn("33:", self.s.sections[-1]["mono"])
