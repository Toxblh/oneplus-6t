# SPDX-License-Identifier: GPL-3.0-or-later
"""Card plugins ported from Flipper Zero firmware (GPL-3.0).

Covers MIFARE Classic key sets and parsers, MIFARE Ultralight parsers and
public MIFARE DESFire file parsers from
applications/main/nfc/plugins/supported_cards.
"""
import datetime
import hashlib
from pathlib import Path

import card_keys as ck

FF = bytes(6)
ZERO = bytes(6)


def _pairs(table):
    return list(table)


def _u16be(b, off=0):
    return int.from_bytes(b[off:off + 2], "big")


def _u32be(b, off=0):
    return int.from_bytes(b[off:off + 4], "big")


def _i16be(b, off=0):
    return int.from_bytes(b[off:off + 2], "big", signed=True)


def _fmt_dt(dt):
    return dt.strftime("%d.%m.%Y %H:%M")


def _from_minutes(minutes, start_year):
    base = datetime.datetime(start_year - 1, 12, 31, tzinfo=datetime.timezone.utc)
    return base + datetime.timedelta(minutes=minutes)


def _from_days(days, start_year):
    base = datetime.datetime(start_year - 1, 12, 31, tzinfo=datetime.timezone.utc)
    return base + datetime.timedelta(days=days)


class ClassicCard:
    def __init__(self, uid, card_type):
        self.uid = uid
        self.card_type = card_type
        self.blocks = {}
        self.keys = {}
        self.sectors = set()

    @property
    def total_sectors(self):
        return {"mini": 5, "1k": 16, "4k": 40}[self.card_type]

    @staticmethod
    def blocks_in_sector(sector):
        return 4 if sector < 32 else 16

    @staticmethod
    def first_block(sector):
        return sector * 4 if sector < 32 else 128 + (sector - 32) * 16

    def block(self, number):
        return self.blocks.get(number, bytes(16))

    def key(self, sector, kind):
        pair = self.keys.get(sector)
        return pair[kind] if pair else None

    def set_key(self, sector, kind, key):
        pair = self.keys.setdefault(sector, [None, None])
        pair[kind] = key


def classic_type(sak):
    if sak == 0x09:
        return "mini"
    if sak in (0x11, 0x18, 0x38):
        return "4k"
    return "1k"


# ------------------------------------------------------------------ KDFs
def microel_keys(uid, card_type):
    if len(uid) != 4:
        return None
    total = sum(uid) % 256
    if total % 2:
        total += 2
    xor_key = bytes([0x01, 0x92, 0xA7, 0x75, 0x2B, 0xF9])
    sum_hex = bytes((total ^ x) & 0xFF for x in xor_key)
    first = sum_hex[0] >> 4
    if first in (0x2, 0x3, 0xA, 0xB):
        key_a = bytes(x ^ 0x40 for x in sum_hex)
    elif first in (0x6, 0x7, 0xE, 0xF):
        key_a = bytes(x ^ 0xC0 for x in sum_hex)
    else:
        key_a = sum_hex
    key_b = bytes(x ^ 0xFF for x in key_a)
    keys = []
    for sector in range(16):
        if sector in (0, 1):
            keys.append((key_a, key_b))
        else:
            keys.append((b"\xff" * 6, b"\xff" * 6))
    return keys


def mizip_keys(uid, card_type):
    if len(uid) != 4:
        return None
    table_a = [[0x09, 0x12, 0x5A, 0x25, 0x89, 0xE5],
               [0xAB, 0x75, 0xC9, 0x37, 0x92, 0x2F],
               [0xE2, 0x72, 0x41, 0xAF, 0x2C, 0x09],
               [0x31, 0x7A, 0xB7, 0x2F, 0x44, 0x90]]
    table_b = [[0xF1, 0x2C, 0x84, 0x53, 0xD8, 0x21],
               [0x73, 0xE7, 0x99, 0xFE, 0x32, 0x41],
               [0xAA, 0x4D, 0x13, 0x76, 0x56, 0xAE],
               [0xB0, 0x13, 0x27, 0x27, 0x2D, 0xFD]]
    order_a = (0, 1, 2, 3, 0, 1)
    order_b = (2, 3, 0, 1, 2, 3)
    gen_a = [None] * 5
    gen_b = [None] * 5
    for j in range(1, 5):
        gen_a[j] = bytes(uid[order_a[i]] ^ table_a[j - 1][i] for i in range(6))
        gen_b[j] = bytes(uid[order_b[i]] ^ table_b[j - 1][i] for i in range(6))
    base = ck.MIZIP_MINI_KEYS if card_type == "mini" else ck.MIZIP_1K_KEYS
    if card_type not in ("mini", "1k"):
        return None
    keys = []
    for i, (a, b) in enumerate(base):
        if i in (1, 2, 3, 4):
            keys.append((gen_a[i], gen_b[i]))
        else:
            keys.append((a, b))
    return keys


def hi_keys(uid, card_type):
    if len(uid) != 7 or card_type != "1k":
        return None
    table_b = [[0x1F, 0xC4, 0x4D, 0x94, 0x6A, 0x31],
               [0x12, 0xC1, 0x5C, 0x70, 0xDF, 0x31],
               [0x56, 0xF0, 0x13, 0x1B, 0x63, 0xF2],
               [0x4E, 0xFA, 0xC2, 0xF8, 0xC9, 0xCC]]
    table_a = [[0xB6, 0xE6, 0xAE, 0x72, 0x91, 0x0D],
               [0x6D, 0x38, 0x50, 0xFB, 0x42, 0x89],
               [0x1E, 0x5F, 0xC7, 0xED, 0xAA, 0x02],
               [0x7E, 0xB9, 0xCA, 0xF1, 0x9C, 0x59]]
    order_a = (0, 1, 2, 3, 0, 2)
    order_b = (1, 3, 3, 2, 1, 0)
    gen_a = [None] * 5
    gen_b = [None] * 5
    for j in range(1, 5):
        gen_a[j] = bytes(uid[order_a[i]] ^ table_a[j - 1][i] for i in range(6))
        gen_b[j] = bytes(uid[order_b[i]] ^ table_b[j - 1][i] for i in range(6))
    keys = []
    for i, (a, b) in enumerate(ck.HI_1K_KEYS):
        if i in (1, 2, 3, 4):
            keys.append((gen_a[i], gen_b[i]))
        else:
            keys.append((a, b))
    return keys


def disney_key(uid):
    if len(uid) != 7:
        return None
    seed = bytearray([0x0A, 0x14, 0xFD, 0x05, 0x07, 0xFF, 0x4B, 0xCD, 0x02, 0x6B,
                      0xA8, 0x3F, 0x0A, 0x3B, 0x89, 0xA9, 0x00, 0x00, 0x00, 0x00,
                      0x00, 0x00, 0x00, 0x28, 0x63, 0x29, 0x20, 0x44, 0x69, 0x73,
                      0x6E, 0x65, 0x79, 0x20, 0x32, 0x30, 0x31, 0x33])
    seed[16:23] = uid
    h = hashlib.sha1(seed).digest()
    return bytes([h[3], h[2], h[1], h[0], h[7], h[6]])


def _skylanders_crc(result, sector):
    result ^= (sector << 40)
    for _ in range(8):
        result = ((result << 1) ^ 0x42F0E1EBA9EA3693 if result & 0x800000000000
                  else result << 1) & 0xFFFFFFFFFFFFFFFF
    return result


def skylanders_keys(uid, card_type):
    if len(uid) != 4 or card_type != "1k":
        return None
    h = 0x9AE903260CC4
    for byte in uid:
        h = _skylanders_crc(h, byte)
    keys = []
    for sector in range(16):
        if sector == 0:
            keys.append((bytes.fromhex("4b0b20107ccb"), bytes(6)))
        else:
            key = _skylanders_crc(h, sector) & 0xFFFFFFFFFFFF
            keys.append((key.to_bytes(8, "little")[:6], bytes(6)))
    return keys


# ------------------------------------------------------------------ helpers
def _table_plugin(name, tables, verify, parse):
    def build(uid, card_type):
        if card_type not in tables:
            return None
        pairs = tables[card_type]
        return {
            "name": name,
            "verify": [(sector, kind, pairs[sector][kind]) for sector, kind in verify],
            "keys": [[(0, a), (1, b)] for a, b in pairs],
            "parse": parse,
        }
    return build


def _merge_pairs(primary, secondary):
    out = []
    for (a1, b1), (a2, b2) in zip(primary, secondary):
        cand = []
        for kind, key in ((0, a1), (0, a2), (1, b1), (1, b2)):
            if (kind, key) not in cand:
                cand.append((kind, key))
        out.append(cand)
    return out


def _plugin_from_keys(name, verify, keys, parse, extra=()):
    return {
        "name": name,
        "verify": verify,
        "keys": keys,
        "extra": list(extra),
        "parse": parse,
    }


# ------------------------------------------------------------------ parsers
def parse_troika(card):
    from dumps import troika
    memory = {i: b.hex() for i, b in card.blocks.items()}
    return list(troika(memory))


def _bcd(value, nibbles=8):
    result = 0
    for i in range(nibbles):
        result += (value & 0xF) * (10 ** i)
        value >>= 4
    return result


def _luhn(number):
    payload = number // 10
    total, pos = 0, 0
    while payload > 0:
        digit = payload % 10
        if pos % 2 == 0:
            digit *= 2
        if digit > 9:
            digit = digit // 10 + digit % 10
        total += digit
        payload //= 10
        pos += 1
    return (10 - total % 10) % 10


def parse_social_moscow(card):
    from dumps import transport_details
    if card.card_type not in ("1k", "4k"):
        return []
    pairs = ck.SOCIAL_MOSCOW_1K_KEYS if card.card_type == "1k" else ck.SOCIAL_MOSCOW_4K_KEYS
    if card.key(15, 0) != pairs[15][0]:
        return []
    if any(i not in card.blocks for i in (60, 21, 4, 5)):
        return []
    b60, b21 = card.block(60), card.block(21)
    card_code = int.from_bytes(b60[1:4], "big")
    card_region = b60[4]
    card_number = int.from_bytes(b60[5:10], "big")
    card_control = b60[10] >> 4
    omc_number = int.from_bytes(b21[1:9], "big")
    year, month = b60[11], b60[12]
    number = (_bcd(card_control, 1) + _bcd(card_number) * 10 +
              _bcd(card_region, 2) * 10 * 10 ** 10 +
              _bcd(card_code, 6) * 10 * 10 ** 10 * 100)
    if _luhn(number) != card_control:
        return []
    rows = [("Номер", f"{card_code:x} {card_region:x} {card_number:x} {card_control:x}"),
            ("OMC", f"{omc_number:x}"),
            ("Действует до", f"{month:02x}/{year:02x} {b60[13]:02x}{b60[14]:02x}")]
    sections = [{"title": "Социальная карта Москвы", "rows": rows}]
    metro = transport_details(card.block(4).hex(), card.block(5).hex())
    if metro:
        sections.append({"title": "Социальная карта · Метро", "rows": metro})
    if 16 in card.blocks and 17 in card.blocks:
        ground = transport_details(card.block(16).hex(), card.block(17).hex())
        if ground:
            sections.append({"title": "Социальная карта · Наземный", "rows": ground})
    return sections


def parse_plantain(card):
    if card.card_type not in ("1k", "4k"):
        return []
    tables = (ck.PLANTAIN_1K_KEYS if card.card_type == "1k" else ck.PLANTAIN_4K_KEYS,
              ck.PLANTAIN_4K_KEYS_LEGACY)
    if not any(card.key(8, 0) == t[8][0] for t in tables):
        return []
    if len(card.uid) not in (4, 7):
        return []
    number = int.from_bytes(card.uid[::-1], "big")
    digits = str(number)
    formatted = "9643 3078 " + " ".join(digits[i:i + 4] for i in range(0, len(digits), 4))
    rows = [("Номер", formatted.strip())]
    if any(i not in card.blocks for i in (16, 18, 20, 21)):
        return [{"title": "Плантэйн", "rows": rows}]
    b16, b18, b20, b21 = (card.block(i) for i in (16, 18, 20, 21))
    balance = int.from_bytes(b16[:4], "little") // 100
    rows.append(("Баланс", f"{balance} ₽"))
    trips_metro, trips_ground = b21[0], b21[1]
    rows.append(("Поездок", str(trips_metro + trips_ground)))
    trip_minutes = int.from_bytes(b21[2:5], "little") + 24 * 60
    rows.append(("Начало поездки", _fmt_dt(_from_minutes(trip_minutes, 2010))))
    rows.append(("Валидатор", str(int.from_bytes(b20[4:6], "little"))))
    rows.append(("Тариф", f"{int.from_bytes(b20[6:8], 'little') // 100} ₽"))
    rows.append(("Метро", str(trips_metro)))
    rows.append(("Наземный", str(trips_ground)))
    pay_minutes = int.from_bytes(b18[2:5], "little") + 24 * 60
    rows.append(("Последняя оплата", _fmt_dt(_from_minutes(pay_minutes, 2010))))
    rows.append(("Сумма", f"{int.from_bytes(b18[8:11], 'little') // 100} ₽"))
    return [{"title": "Плантэйн", "rows": rows}]


def parse_two_cities(card):
    if card.card_type != "4k" or card.key(4, 0) != ck.TWO_CITIES_4K_KEYS[4][0]:
        return []
    if any(i not in card.blocks for i in (0, 16, 32, 33)):
        return []
    b0, b16, b32, b33 = (card.block(i) for i in (0, 16, 32, 33))
    balance = int.from_bytes(b16[:4], "little") // 100
    card_number = int.from_bytes(b0[:7][::-1], "big")
    troika_balance = int.from_bytes(b33[5:7], "big") // 25
    troika_number = int.from_bytes(b32[2:6], "big") >> 4
    return [{"title": "Тройка + Плантэйн", "rows": [
        ("Плантэйн номер", str(card_number)),
        ("Плантэйн баланс", f"{balance} ₽"),
        ("Тройка номер", str(troika_number)),
        ("Тройка баланс", f"{troika_balance} ₽"),
    ]}]


def _bip_ts(block):
    b = block
    day = (((b[1] << 8) + b[0]) >> 6) & 0x1F
    month = (((b[1] << 8) + b[0]) >> 11) & 0xF
    year = 2000 + ((((b[2] << 8) + b[1]) >> 7) & 0x1F)
    hour = (((b[3] << 8) + b[2]) >> 4) & 0x1F
    minute = (((b[3] << 8) + b[2]) >> 9) & 0x3F
    second = (((b[4] << 8) + b[3]) >> 7) & 0x3F
    return (year, month, day, hour, minute, second)


def _bip_ts_key(ts):
    return ts


def _bip_ts_str(ts):
    return "%04u-%02u-%02u %02u:%02u:%02u" % ts


def parse_bip(card):
    if card.card_type != "1k" or card.key(0, 0) != ck.BIP_KEYS[0][0]:
        return []
    if any(i not in card.blocks for i in (4, 33, 21, 40, 41, 42, 44, 45, 46)):
        return []
    b4, b33, b21 = card.block(4), card.block(33), card.block(21)
    card_id = int.from_bytes(b4[4:8], "little")
    balance = int.from_bytes(b33[0:2], "little")
    flags = int.from_bytes(b33[2:4], "little")
    trip_window = _bip_ts(b21)
    rows = [("Номер карты", str(card_id)),
            ("Баланс", f"${balance} (флаги {flags})"),
            ("Окно поездки до", _bip_ts_str(trip_window))]
    top_ups = []
    for i in range(3):
        block = card.block(40 + i)
        if block[:15] == bytes(15):
            top_ups.append(((0, 0, 0, 0, 0, 0), 0))
        else:
            top_ups.append((_bip_ts(block), int.from_bytes(block[9:11], "little") >> 2))
    newest = max(range(3), key=lambda i: _bip_ts_key(top_ups[i][0]))
    for n in range(3):
        ts, amount = top_ups[(3 + newest - n) % 3]
        rows.append((f"Пополнение {n + 1}", f"+${amount} @ {_bip_ts_str(ts)}"))
    charges = []
    for i in range(3):
        block = card.block(44 + i)
        if block[:15] == bytes(15):
            charges.append(((0, 0, 0, 0, 0, 0), 0))
        else:
            charges.append((_bip_ts(block), int.from_bytes(block[10:12], "little") >> 2))
    newest = max(range(3), key=lambda i: _bip_ts_key(charges[i][0]))
    for n in range(3):
        ts, amount = charges[(3 + newest - n) % 3]
        rows.append((f"Списание {n + 1}", f"-${amount} @ {_bip_ts_str(ts)}"))
    return [{"title": "Tarjeta Bip!", "rows": rows}]


def parse_aime(card):
    key = bytes.fromhex("574343467632")
    if card.key(0, 0) != key or 1 not in card.blocks or 2 not in card.blocks:
        return []
    b1, b2 = card.block(1), card.block(2)
    if b1[:4] != b"SBSD":
        return []
    code = b2[6:16]
    code_str = "%02x%02x %02x%02x %02x%02x %02x%02x %02x%02x" % tuple(code)
    if any(c != " " and not ("0" <= c <= "9") for c in code_str):
        return []
    return [{"title": "Aime Card", "rows": [
        ("Access Code", code_str),
        ("Checksum", b1[13:16].hex().upper()),
    ]}]


def _value_block(block):
    value = int.from_bytes(block[0:4], "little")
    inv = int.from_bytes(block[4:8], "little")
    if value != (~inv & 0xFFFFFFFF) or int.from_bytes(block[8:12], "little") != value:
        return None
    addr = block[12]
    if block[13] != (~addr & 0xFF) or block[14] != addr or block[15] != (~addr & 0xFF):
        return None
    return value, addr


def parse_banapass(card):
    key_a = bytes.fromhex("6090d00632f5")
    if card.key(0, 0) != key_a or 1 not in card.blocks or 2 not in card.blocks:
        return []
    b1, b2 = card.block(1), card.block(2)
    if b1[2:7] != b"NBGIC":
        return []
    rows = [("Magic", b1[2:8].decode("latin1", "replace")),
            ("Checksum", b1[8:16].hex(" ").upper())]
    if b2 == bytes(16):
        rows.append(("Код доступа", "Считайте клон в автомате CHUNITHM/maimai"))
    else:
        key_b = card.key(0, 1)
        if key_b == bytes.fromhex("019761aa8082"):
            value = _value_block(b2)
            if value:
                rows.append(("Value", f"{value[0]:08X}"))
            else:
                rows.append(("Value", "Некорректный value block"))
        elif key_b == bytes.fromhex("574343467632"):
            code = b2[6:16]
            code_str = " ".join(f"{code[i]:02X}{code[i + 1]:02X}" for i in range(0, 10, 2))
            bcd = all((x >> 4) <= 9 and (x & 0xF) <= 9 for x in code)
            rows.append(("Access Code", code_str))
            rows.append(("BCD", "Да" if bcd else "Нет"))
            if (code[0] >> 4) != 3:
                rows.append(("Проверка", f"Ожидался префикс 3, получено {code[0] >> 4}"))
    return [{"title": "Banapass", "rows": rows}]


def parse_hi(card):
    if card.key(0, 1) != bytes.fromhex("30871cf60cf1"):
        return []
    return [{"title": "HI! Card", "rows": [("UID", card.uid.hex(" ").upper())]}]


def _clz32(x):
    return 32 - x.bit_length() if x else 32


def _bswap32(x):
    return int.from_bytes(x.to_bytes(4, "little"), "big")


def _bswap64(x):
    return int.from_bytes(x.to_bytes(8, "little"), "big")


def parse_hid(card):
    if card.key(1, 0) != bytes.fromhex("484944204953") or 5 not in card.blocks:
        return []
    cred = card.block(5)[8:16]
    h0 = int.from_bytes(cred[0:4], "little")
    h1 = int.from_bytes(cred[4:8], "little")
    if h0 == 0 and h1 == 0:
        return []
    if h0 == 0:
        bit_length = 31 - _clz32(_bswap32(h1))
    else:
        bit_length = 63 - _clz32(_bswap32(h0))
    if bit_length == 0:
        return []
    sentinel = _bswap64(1 << bit_length)
    swapped = _bswap64(int.from_bytes(cred, "little") ^ sentinel)
    if swapped == 0:
        return []
    return [{"title": "HID Card", "rows": [
        ("Бит", str(bit_length)),
        ("Код", f"{swapped:x}"),
    ]}]


def parse_hworld(card):
    if card.card_type != "1k" or card.key(1, 0) != bytes.fromhex("543071543071"):
        return []
    if 5 not in card.blocks:
        return []
    is_vip = (card.key(5, 1) == bytes.fromhex("200510241234") or
              card.key(0, 0) == bytes(6))
    b5 = card.block(5)
    room_floor, room_num = b5[13], b5[14]
    rows = [("Тип", "VIP" if is_vip else "Обычный"),
            ("Комната", f"{room_floor}{room_num:02d}"),
            ("Заезд", f"{2000 + b5[2]:04d}-{b5[3]:02d}-{b5[4]:02d} {b5[5]:02d}:{b5[6]:02d}"),
            ("Выезд", f"{2000 + b5[7]:04d}-{b5[8]:02d}-{b5[9]:02d} {b5[10]:02d}:{b5[11]:02d}")]
    return [{"title": "H World", "rows": rows}]


def parse_microel(card):
    keys = microel_keys(card.uid, card.card_type)
    if not keys or card.key(0, 0) != keys[0][0]:
        return []
    if 4 not in card.blocks or 5 not in card.blocks:
        return []
    b4, b5 = card.block(4), card.block(5)
    balance = int.from_bytes(b4[5:7], "little")
    prev = int.from_bytes(b5[5:7], "little")
    return [{"title": "Microel", "rows": [
        ("UID", card.uid.hex(" ").upper()),
        ("Текущий баланс", f"{balance // 100}.{balance % 100:02d} E"),
        ("Предыдущий баланс", f"{prev // 100}.{prev % 100:02d} E"),
    ]}]


def parse_mizip(card):
    if card.key(0, 1) != bytes.fromhex("b4c132439eef"):
        return []
    if 8 not in card.blocks or 9 not in card.blocks or 10 not in card.blocks:
        return []
    credit_ptr, prev_ptr = (9, 8) if card.block(10)[0] == 0x55 else (8, 9)
    b, p = card.block(credit_ptr), card.block(prev_ptr)
    balance = int.from_bytes(b[1:3], "little")
    prev = int.from_bytes(p[1:3], "little")
    return [{"title": "MiZIP", "rows": [
        ("UID", card.uid.hex(" ").upper()),
        ("Текущий баланс", f"{balance // 100}.{balance % 100:02d} E"),
        ("Предыдущий баланс", f"{prev // 100}.{prev % 100:02d} E"),
    ]}]


def parse_washcity(card):
    if card.key(1, 0) != bytes.fromhex("c78a3d0e1bcd") or 4 not in card.blocks:
        return []
    balance = _u16be(card.block(4), 2)
    return [{"title": "WashCity", "rows": [
        ("Номер карты", card.uid.hex().upper()),
        ("Баланс", f"{balance // 100}.{balance % 100:02d} EUR"),
    ]}]


_SKYLANDERS = None


def _skylanders_names():
    global _SKYLANDERS
    if _SKYLANDERS is None:
        _SKYLANDERS = {}
        path = Path(__file__).resolve().parent / "flipper" / "skylanders.nfc"
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                if ":" in line and not line.startswith("#"):
                    k, v = line.split(":", 1)
                    _SKYLANDERS[k.strip()] = v.strip()
        except OSError:
            pass
    return _SKYLANDERS


def parse_skylanders(card):
    if card.key(0, 0) != bytes.fromhex("4b0b20107ccb") or 1 not in card.blocks:
        return []
    ident = int.from_bytes(card.block(1)[0:2], "little")
    if ident == 0:
        return []
    name = _skylanders_names().get(f"{ident:04X}", f"ID {ident:04X}")
    return [{"title": "Skylanders", "rows": [("Персонаж", name)]}]


def parse_disney(card):
    key = disney_key(card.uid)
    if not key or card.key(0, 0) != key:
        return []
    return [{"title": "Disney Infinity", "rows": []}]


def parse_hotels(card):
    if card.card_type not in ("1k", "4k"):
        return []
    kind = None
    if card.key(1, 0) == bytes.fromhex("2a2c13cc242a"):
        kind = "Saflok"
    elif card.key(1, 0) == bytes.fromhex("8a19d40cf2b5"):
        kind = "Onity"
    elif card.key(2, 1) == bytes.fromhex("0000014b5c31"):
        kind = "VingCard"
    if not kind:
        return []
    return [{"title": "Отель", "rows": [("Тип", kind)]}]


# --------------------------------------------------------- extra parsers
GALLAGHER_DECODE = bytes([
    47, 110, 221, 223, 29, 15, 176, 118, 173, 175, 127, 187, 119, 133, 17, 109,
    244, 210, 132, 66, 235, 247, 52, 85, 74, 58, 16, 113, 231, 161, 98, 26,
    62, 76, 20, 211, 94, 178, 125, 86, 188, 39, 130, 96, 227, 174, 31, 155,
    170, 43, 149, 73, 115, 225, 146, 121, 145, 56, 108, 25, 14, 169, 226, 141,
    102, 199, 90, 245, 28, 128, 153, 190, 78, 65, 240, 232, 166, 32, 171, 135,
    200, 30, 160, 89, 123, 12, 195, 60, 97, 204, 64, 158, 6, 82, 27, 50,
    140, 18, 147, 191, 239, 59, 37, 13, 194, 136, 209, 224, 7, 45, 112, 198,
    41, 106, 77, 71, 38, 163, 228, 139, 246, 151, 44, 93, 61, 215, 150, 40,
    2, 8, 48, 167, 34, 201, 101, 248, 183, 180, 138, 202, 185, 242, 208, 23,
    255, 70, 251, 154, 186, 143, 182, 105, 104, 142, 33, 111, 196, 203, 179, 206,
    81, 212, 129, 0, 46, 156, 116, 99, 69, 217, 22, 53, 95, 237, 120, 159,
    1, 72, 4, 193, 51, 214, 79, 148, 222, 49, 157, 10, 172, 24, 75, 205,
    152, 184, 55, 162, 131, 236, 3, 216, 218, 229, 122, 107, 83, 213, 21, 164,
    67, 233, 144, 103, 88, 192, 165, 250, 42, 177, 117, 80, 57, 92, 230, 220,
    137, 252, 207, 254, 249, 87, 84, 100, 168, 238, 35, 11, 241, 234, 253, 219,
    189, 9, 181, 91, 5, 134, 19, 243, 36, 197, 63, 68, 114, 124, 126, 54,
])


def parse_gallagher(card):
    if card.card_type not in ("1k", "4k"):
        return []
    start = card.first_block(15)
    if start not in card.blocks or start + 1 not in card.blocks:
        return []
    b0, b1 = card.block(start), card.block(start + 1)
    if int.from_bytes(b0[:8], "big") != (~int.from_bytes(b0[8:16], "big") & 0xFFFFFFFFFFFFFFFF):
        return []
    if b1 != b"www.cardax.com  ":
        return []
    d = [GALLAGHER_DECODE[x] for x in b0[:8]]
    region = (d[3] >> 1) & 0x0F
    facility = ((d[5] & 0x0F) << 12) + (d[1] << 4) + ((d[7] >> 4) & 0x0F)
    number = (d[0] << 16) + ((d[4] & 0x1F) << 11) + (d[2] << 3) + ((d[3] >> 5) & 0x07)
    issue = d[7] & 0x0F
    letter = chr(ord("A") + region) if region < 16 else "?"
    return [{"title": "Gallagher NZ", "rows": [
        ("Facility", f"{letter}{facility}"),
        ("Card", f"{number} (IL {issue})"),
    ]}]


def parse_umarsh(card):
    if card.card_type != "1k":
        return []
    start = card.first_block(8)
    if any(i not in card.blocks for i in (start, start + 1, start + 2)):
        return []
    b0, b1, b2 = card.block(start), card.block(start + 1), card.block(start + 2)
    h0, h1 = int.from_bytes(b0[:4], "big"), int.from_bytes(b0[4:8], "big")
    if (h0 + h1) & 0xFFFFFFFF != 0xFFFFFFFF:
        return []
    expiry = int.from_bytes(b1[1:3], "big")
    region = (((b1[8] >> 5) & 0x07) << 4) | (b1[12] & 0x0F)
    refill = b1[7]
    number = int.from_bytes(b1[8:12], "big") & 0x3FFFFFFF
    if number == 0:
        return []
    valid_to = int.from_bytes(b2[0:2], "big")
    terminal = int.from_bytes(b2[3:6], "big")
    last_refill = int.from_bytes(b2[6:8], "big")
    rub = int.from_bytes(b2[8:10], "big") & 0x7FFF
    kop = b2[10] & 0x7F
    rows = [("Номер карты", str(number)), ("Регион", f"{region:02d}"),
            ("Терминал", str(terminal)), ("Пополнений", str(refill)),
            ("Баланс", f"{rub}.{kop:02d} RUR")]
    for label, value in (("Действует до", expiry), ("Годен до", valid_to),
                         ("Последнее пополнение", last_refill)):
        if value:
            year = 2000 + (value >> 9)
            month = (value >> 5) & 0x0F
            day = value & 0x1F
            rows.append((label, f"{day:02d}.{month:02d}.{year}"))
    return [{"title": "Умарш", "rows": rows}]


def parse_ndef_mfc(card):
    from nfcd import ndef_records, t2t_ndef
    if card.card_type not in ("1k", "4k", "mini"):
        return []
    sector_count = card.total_sectors
    mad_key = bytes.fromhex("a0a1a2a3a4a5")
    ndef_sectors = set()
    for block, base_sector, aid_count in ((1, 0, 15), (64, 16, 23)):
        sector = 0 if block == 1 else 16
        if sector >= sector_count or block not in card.blocks:
            continue
        if card.key(sector, 0) != mad_key:
            continue
        mad = card.block(block)
        for idx in range(aid_count):
            off = 2 + idx * 2
            if mad[off:off + 2] == b"\x03\xe1":
                ndef_sectors.add(base_sector + idx + 1)
    if not ndef_sectors:
        return []
    data = []
    for sector in range(sector_count):
        if sector == 16:
            continue
        first = card.first_block(sector)
        count = card.blocks_in_sector(sector) - 1
        for b in range(first, first + count):
            data.append(card.block(b))
    virtual = b"".join(data)
    sections = []
    for sector in sorted(ndef_sectors):
        if sector >= sector_count:
            continue
        if sector < 32:
            block_index = sector * 3 - (3 if sector >= 16 else 0)
        else:
            block_index = 93 + (sector - 32) * 15
        start = block_index * 16
        msg = t2t_ndef(virtual[start:])
        if msg:
            sections.append({"title": "NDEF (MIFARE Classic)",
                             "rows": ndef_records(msg)})
    return sections


# ------------------------------------------------------------ plugin list
def _hotels_plugin(uid, card_type):
    if card_type not in ("1k", "4k"):
        return None
    saflok = bytes.fromhex("2a2c13cc242a")
    onity = bytes.fromhex("8a19d40cf2b5")
    ving = bytes.fromhex("0000014b5c31")
    total = {"1k": 16, "4k": 40}[card_type]
    keys = [[(0, b"\xff" * 6), (1, b"\xff" * 6)] for _ in range(total)]
    keys[1] = [(0, saflok), (0, onity), (1, b"\xff" * 6)]
    keys[2] = [(0, b"\xff" * 6), (1, ving)]
    return _plugin_from_keys("Hotels", [(1, 0, saflok), (1, 0, onity), (2, 1, ving)],
                             keys, parse_hotels)


def classic_plugins(uid, card_type):
    out = []
    # Troika
    if card_type in ("1k", "4k"):
        pairs = ck.TROIKA_1K_KEYS if card_type == "1k" else ck.TROIKA_4K_KEYS
        sector = 11 if card_type == "1k" else 8
        out.append(_plugin_from_keys("Troika", [(sector, 0, pairs[sector][0])],
                                     [[(0, a), (1, b)] for a, b in pairs], parse_troika))
    # Social Moscow
    if card_type in ("1k", "4k"):
        pairs = ck.SOCIAL_MOSCOW_1K_KEYS if card_type == "1k" else ck.SOCIAL_MOSCOW_4K_KEYS
        out.append(_plugin_from_keys("Social Moscow", [(15, 0, pairs[15][0])],
                                     [[(0, a), (1, b)] for a, b in pairs],
                                     parse_social_moscow))
    # Plantain
    if card_type in ("1k", "4k"):
        normal = ck.PLANTAIN_1K_KEYS if card_type == "1k" else ck.PLANTAIN_4K_KEYS
        legacy = ck.PLANTAIN_4K_KEYS_LEGACY if card_type == "4k" else normal
        keys = _merge_pairs(normal, legacy)
        out.append(_plugin_from_keys("Plantain", [(8, 0, normal[8][0])],
                                     keys, parse_plantain))
    # Two Cities
    if card_type == "4k":
        pairs = ck.TWO_CITIES_4K_KEYS
        out.append(_plugin_from_keys("Two Cities", [(4, 0, pairs[4][0])],
                                     [[(0, a), (1, b)] for a, b in pairs],
                                     parse_two_cities))
    # BIP
    if card_type == "1k":
        pairs = ck.BIP_KEYS
        out.append(_plugin_from_keys("BIP", [(0, 0, pairs[0][0])],
                                     [[(0, a), (1, b)] for a, b in pairs], parse_bip))
    # Aime
    aime = bytes.fromhex("574343467632")
    out.append(_plugin_from_keys("Aime", [(0, 0, aime)],
                                 [[(0, aime), (1, aime)] for _ in range(
                                     {"mini": 5, "1k": 16, "4k": 40}[card_type])],
                                 parse_aime))
    # Banapass
    if card_type == "1k":
        pairs_a = ck.BANAPASS_KEYS_IF_ACCESS_CODE
        pairs_v = ck.BANAPASS_KEYS_IF_VALUE_BLOCK
        keys = _merge_pairs(pairs_v, pairs_a)
        extra = [(0, 1, pairs_a[0][1]), (0, 1, pairs_v[0][1])]
        out.append(_plugin_from_keys("Banapass", [(0, 0, pairs_v[0][0])],
                                     keys, parse_banapass, extra))
    # HI!
    if card_type == "1k":
        hk = hi_keys(uid, card_type)
        if hk:
            out.append(_plugin_from_keys("HI!", [(0, 1, hk[0][1])],
                                         [[(0, a), (1, b)] for a, b in hk], parse_hi))
    # HID
    hid = bytes.fromhex("484944204953")
    if card_type in ("1k", "4k"):
        total = {"1k": 16, "4k": 40}[card_type]
        out.append(_plugin_from_keys("HID", [(1, 0, hid)],
                                     [[(0, hid), (1, hid)] for _ in range(total)],
                                     parse_hid))
    # H World
    if card_type == "1k":
        keys = _merge_pairs(ck.HWORLD_STANDARD_KEYS, ck.HWORLD_VIP_KEYS)
        out.append(_plugin_from_keys("H World",
                                     [(1, 0, ck.HWORLD_STANDARD_KEYS[1][0])],
                                     keys, parse_hworld,
                                     extra=[(5, 1, ck.HWORLD_VIP_KEYS[5][1])]))
    # Microel
    if card_type == "1k":
        mk = microel_keys(uid, card_type)
        if mk:
            out.append(_plugin_from_keys("Microel", [(0, 0, mk[0][0])],
                                         [[(0, a), (1, b)] for a, b in mk],
                                         parse_microel))
    # MiZIP
    if card_type in ("1k", "mini"):
        zk = mizip_keys(uid, card_type)
        if zk:
            out.append(_plugin_from_keys("MiZIP", [(0, 1, zk[0][1])],
                                         [[(0, a), (1, b)] for a, b in zk],
                                         parse_mizip))
    # WashCity
    if card_type == "1k":
        pairs = ck.WASHCITY_1K_KEYS
        out.append(_plugin_from_keys("WashCity", [(1, 0, pairs[1][0])],
                                     [[(0, a), (1, b)] for a, b in pairs],
                                     parse_washcity))
    # Skylanders
    if card_type == "1k":
        sk = skylanders_keys(uid, card_type)
        if sk:
            out.append(_plugin_from_keys("Skylanders", [(0, 0, sk[0][0])],
                                         [[(0, a), (1, b)] for a, b in sk],
                                         parse_skylanders))
    # Disney Infinity
    if card_type in ("mini", "1k", "4k"):
        dk = disney_key(uid)
        if dk:
            total = {"mini": 5, "1k": 16, "4k": 40}[card_type]
            out.append(_plugin_from_keys("Disney Infinity", [(0, 0, dk)],
                                         [[(0, dk), (1, dk)] for _ in range(total)],
                                         parse_disney))
    # Hotels (keys are known, parse only in Flipper)
    hp = _hotels_plugin(uid, card_type)
    if hp:
        out.append(hp)
    return out


EXTRA_PARSERS = (parse_gallagher, parse_umarsh, parse_ndef_mfc)


def extra_sections(card):
    sections = []
    for parser in EXTRA_PARSERS:
        try:
            sections.extend(parser(card) or [])
        except (IndexError, ValueError, KeyError):
            pass
    return sections


# ------------------------------------------------------- Ultralight parsers
def parse_ultralight(pages):
    pages = [bytes(p) for p in pages]
    sections = []
    if len(pages) > 9 and pages[4][:2] == b"\x45\xd9":
        layout = pages[5][2] & 0x0F
        if layout == 0x0A:
            rides = pages[8][0]
        elif layout == 0x0D:
            rides = pages[9][1]
        else:
            rides = None
        p4, p5 = pages[4], pages[5]
        serial = ((p4[2] & 0x0F) << 28) | (p4[3] << 20) | (p5[0] << 12) | (p5[1] << 4) | (p5[2] >> 4)
        rows = [("Номер", str(serial))]
        if rides is not None:
            rows.append(("Осталось поездок", str(rides)))
        sections.append({"title": "All-In-One", "rows": rows})
    if len(pages) > 14:
        latest = None
        if pages[12][0] == 0x02:
            latest = 12
        elif pages[14][0] == 0x02:
            latest = 14
        if latest:
            partial = pages[latest - 1]
            full = pages[9]
            partial_val = int.from_bytes(partial, "big") >> (32 - 3 - 20) & 0xFFFFF
            full_val = int.from_bytes(full, "big") >> (32 - 27) & 0x7FFFFFF
            if partial_val == (full_val & 0xFFFFF) and partial_val and full_val:
                year = ((full_val & 0x7F00000) >> 20) + 2000
                month = (full_val & 0xF0000) >> 16
                day = (full_val & 0xF800) >> 11
                hour = (full_val & 0x7C0) >> 6
                minute = full_val & 0x3F
                balance = int.from_bytes(pages[8][2:4], "big")
                sections.append({"title": "TRT Tianjin Metro", "rows": [
                    ("Билет", "Разовая поездка"),
                    ("Баланс", f"{balance // 100}.{balance % 100:02d} RMB"),
                    ("Дата продажи", f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}"),
                ]})
    return sections


# ----------------------------------------------------------- DESFire parsers
def _desfire_file(app, fid, ftype, min_size):
    info = app.get(fid)
    if not info or info.get("type") != ftype or not info.get("data"):
        return None
    data = info["data"]
    return data if len(data) >= min_size else None


def parse_desfire_itso(app):
    data = _desfire_file(app, 0x0F, 0, 32)
    if not data:
        return []
    x1 = int.from_bytes(data[0:8], "big")
    x2 = int.from_bytes(data[8:16], "big")
    card_buff = f"{x1:x}{x2:x}"
    cardp = card_buff[4:22]
    if not cardp.startswith("633597"):
        return []
    date_buff = f"{x2:x}"
    datep = date_buff[12:17]
    try:
        date_stamp = int(datep, 16)
    except ValueError:
        return []
    stamp = date_stamp * 24 * 60 * 60 + 852076800
    dt = datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc)
    groups = []
    pos = 0
    for count in (6, 4, 4, 4):
        groups.append(cardp[pos:pos + count])
        pos += count
    return [{"title": "ITSO Card", "rows": [
        ("Номер", " ".join(groups)),
        ("Действует до", dt.strftime("%d.%m.%Y")),
    ]}]


def parse_desfire_opal(app):
    data = _desfire_file(app, 7, 0, 16)
    if not data or len(data) != 16:
        return []
    v = int.from_bytes(data, "little")
    serial = v & 0xFFFFFFFF; v >>= 32
    check_digit = v & 0xF; v >>= 4
    blocked = bool(v & 1); v >>= 1
    txn_number = v & 0xFFFF; v >>= 16
    balance = v & 0x1FFFFF
    if balance & 0x100000:
        balance -= 0x200000
    v >>= 21
    days = v & 0x7FFF; v >>= 15
    minutes = v & 0x7FF; v >>= 11
    mode = v & 7; v >>= 3
    usage = v & 0xF; v >>= 4
    auto_topup = bool(v & 1); v >>= 1
    weekly = v & 0xF
    if check_digit > 9:
        return []
    modes = ["Rail / Metro", "Ferry / Light Rail", "Bus", "Unknown mode", "Manly Ferry"]
    usages = ["New / Unused", "Tap on: new journey", "Tap on: transfer from same mode",
              "Tap on: transfer from other mode", None, None, None, "Tap off: distance fare",
              "Tap off: flat fare", "Automated tap off: failed to tap off",
              "Tap off: end of trip without start", "Tap off: reversal", "Tap on: rejected",
              "Unknown usage"]
    is_manly = 4 <= usage <= 6
    mode_s = modes[4 if is_manly else (mode if mode <= 4 else 3)]
    usage_s = usages[(usage - 3) if is_manly else (usage if usage <= 12 else 13)]
    dt = datetime.datetime(1980, 1, 1, tzinfo=datetime.timezone.utc) + \
        datetime.timedelta(days=days, minutes=minutes)
    sign = "-" if balance < 0 else ""
    balance = abs(balance)
    serial2 = serial // 10000000
    serial3 = (serial // 1000) % 10000
    serial4 = serial % 1000
    rows = [("Баланс", f"{sign}${balance // 100}.{balance % 100:02d}"),
            ("Номер", f"3085 22{serial2:02d} {serial3:04d} {serial4:03d}{check_digit}"),
            ("Режим", f"{mode_s}, {usage_s}"),
            ("Время", dt.strftime("%d.%m.%Y %H:%M")),
            ("Поездок за неделю", str(weekly)),
            ("Транзакция", f"#{txn_number}")]
    if auto_topup:
        rows.append(("Автопополнение", "включено"))
    if blocked:
        rows.append(("Карта", "заблокирована"))
    return [{"title": "Opal", "rows": rows}]


def parse_desfire_myki(app):
    data = _desfire_file(app, 0x0F, 0, 8)
    if not data:
        return []
    top = int.from_bytes(data[0:4], "little")
    bottom = int.from_bytes(data[4:8], "little")
    if top != 308425 or not (10000000 <= bottom < 100000000):
        return []
    number = top * 1000000000 + bottom * 10
    number += _luhn(number)
    s = str(number)
    groups = []
    pos = 0
    for count in (1, 5, 4, 4, 1):
        groups.append(s[pos:pos + count])
        pos += count
    return [{"title": "myki", "rows": [("Номер", " ".join(groups))]}]


_CLIPPER_AGENCIES = {
    0x0001: "AC Transit", 0x0004: "BART", 0x0006: "Caltrain", 0x0008: "CCTA",
    0x000B: "GGT", 0x000F: "SamTrans", 0x0011: "VTA", 0x0012: "Muni",
    0x0019: "GG Ferry", 0x001B: "SF Bay Ferry",
}
_CLIPPER_ZONES = {
    0x0004: {0x0001: "Colma", 0x0002: "Daly City", 0x0003: "Balboa Park",
             0x0004: "Glen Park", 0x0005: "24th St Mission", 0x0006: "16th St Mission",
             0x0007: "Civic Center/UN Plaza", 0x0008: "Powell St",
             0x0009: "Montgomery St", 0x000A: "Embarcadero", 0x000B: "West Oakland",
             0x000C: "12th St/Oakland City Center", 0x000D: "19th St/Oakland",
             0x000E: "MacArthur", 0x000F: "Rockridge", 0x0010: "Orinda",
             0x0011: "Lafayette", 0x0012: "Walnut Creek", 0x0013: "Pleasant Hill",
             0x0014: "Concord", 0x0015: "North Concord/Martinez",
             0x0016: "Pittsburg/Bay Point", 0x0017: "Ashby", 0x0018: "Downtown Berkeley",
             0x0019: "North Berkeley", 0x001A: "El Cerrito Plaza",
             0x001B: "El Cerrito Del Norte", 0x001C: "Richmond", 0x001D: "Lake Merritt",
             0x001E: "Fruitvale", 0x001F: "Coliseum", 0x0020: "San Leandro",
             0x0021: "Bay Fair", 0x0022: "Hayward", 0x0023: "South Hayward",
             0x0024: "Union City", 0x0025: "Fremont", 0x0026: "Castro Valley",
             0x0027: "Dublin/Pleasanton", 0x0028: "South San Francisco",
             0x0029: "San Bruno", 0x002A: "SFO Airport", 0x002B: "Millbrae",
             0x002C: "West Dublin/Pleasanton", 0x002D: "OAK Airport",
             0x002E: "Warm Springs/South Fremont", 0x002F: "Milpitas",
             0x0030: "Berryessa/North San Jose"},
    0x0006: {0x0001: "Zone 1", 0x0002: "Zone 2", 0x0003: "Zone 3",
             0x0004: "Zone 4", 0x0005: "Zone 5", 0x0006: "Zone 6"},
    0x0012: {0x0000: "City Street", 0x0005: "Embarcadero", 0x0006: "Montgomery",
             0x0007: "Powell", 0x0008: "Civic Center", 0x0009: "Van Ness",
             0x000A: "Church", 0x000B: "Castro", 0x000C: "Forest Hill",
             0x000D: "West Portal", 0x0019: "Union Square/Market Street",
             0x001A: "Chinatown - Rose Pak", 0x001B: "Yerba Buena/Moscone"},
}


def _epoch_1900(seconds):
    return datetime.datetime(1900, 1, 1, tzinfo=datetime.timezone.utc) + \
        datetime.timedelta(seconds=seconds)


def parse_desfire_clipper(app, description):
    id_data = _desfire_file(app, 8, 0, 5)
    cash_data = _desfire_file(app, 2, 1, 32)
    if not id_data or not cash_data:
        return []
    serial = int.from_bytes(id_data[1:5], "big")
    counter = _u16be(cash_data, 2)
    updated = _u32be(cash_data, 4)
    terminal = _u16be(cash_data, 8)
    txn = _u16be(cash_data, 0x10)
    balance = _i16be(cash_data, 0x12)
    sign = "-" if balance < 0 else ""
    balance = abs(balance)
    rows = [("Серийный номер", str(serial)),
            ("Баланс", f"{sign}${balance // 100}.{balance % 100:02d}"),
            ("Тип", description)]
    rows.append(("Обновлено", _epoch_1900(updated).strftime("%d.%m.%Y %H:%M:%S")
                 if updated else "Никогда"))
    rows += [("Терминал", f"0x{terminal:04x}"),
             ("Транзакция", str(txn)), ("Счётчик", str(counter))]
    sections = [{"title": "Clipper", "rows": rows}]
    hist_index = _desfire_file(app, 6, 1, 16)
    history = _desfire_file(app, 14, 0, 512)
    if hist_index and history:
        rides = []
        for i in range(16):
            rec_num = hist_index[i]
            if rec_num == 0xFF:
                break
            offset = rec_num * 0x20
            if offset + 0x20 > len(history):
                break
            rec = history[offset:offset + 0x20]
            if rec[0] != 0x10:
                break
            agency_id = _u16be(rec, 2)
            if agency_id == 0:
                break
            fare = _i16be(rec, 6)
            vehicle = _u16be(rec, 0x0A)
            time_on = _u32be(rec, 0x0C)
            time_off = _u32be(rec, 0x10)
            zone_on = _u16be(rec, 0x14)
            zone_off = _u16be(rec, 0x16)
            agency = _CLIPPER_AGENCIES.get(agency_id, "Unknown")
            zones = _CLIPPER_ZONES.get(agency_id, {})
            on_name = zones.get(zone_on, "Unknown")
            off_name = zones.get(zone_off, "Unknown")
            ride = [("Дата", _epoch_1900(time_on).strftime("%d.%m.%Y %H:%M:%S")),
                    ("Тариф", f"${fare // 100}.{abs(fare) % 100:02d}"),
                    ("Агентство", f"{agency} ({agency_id:04x})"),
                    ("Вход", f"{on_name} ({zone_on:04x})")]
            if vehicle:
                ride.append(("Транспорт", str(vehicle)))
            if time_off:
                ride.append(("Выход", f"{off_name} ({zone_off:04x})"))
                ride.append(("Время выхода", _epoch_1900(time_off).strftime("%d.%m.%Y %H:%M:%S")))
            rides.append(ride)
        if rides:
            sections.append({"title": "Clipper · Поездки",
                             "rows": [("Поездка %d" % (i + 1),
                                       "; ".join(f"{k}: {v}" for k, v in r))
                                      for i, r in enumerate(rides)]})
    return sections


def parse_desfire(apps):
    """apps: {aid_raw_bytes: {fid: {"type": 0|1, "data": bytes}}}"""
    sections = []
    for aid, app in apps.items():
        if aid == bytes.fromhex("9011f2"):
            sections.extend(parse_desfire_clipper(app, "Card"))
        elif aid == bytes.fromhex("9111f2"):
            sections.extend(parse_desfire_clipper(app, "Mobile Device"))
        elif aid == bytes.fromhex("1602a0"):
            sections.extend(parse_desfire_itso(app))
        elif aid == bytes.fromhex("314553"):
            sections.extend(parse_desfire_opal(app))
        elif aid == bytes.fromhex("0011f2"):
            sections.extend(parse_desfire_myki(app))
    return sections
