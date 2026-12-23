# SPDX-License-Identifier: GPL-3.0-or-later
"""NXP TAG-CMD MIFARE Classic support with Flipper Zero key sets."""
import json
import stat
from pathlib import Path

import flipper_cards as fc
from dumps import troika


def keys_for(uid, folder=Path("/etc/nfc-reader")):
    if len(uid) not in (4, 7, 10):
        return {}
    path = folder / (uid.hex() + ".json")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {}
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or
            info.st_mode & 0o077 or info.st_size > 8192):
        raise ValueError
    return parse_keys(json.loads(path.read_text(encoding="ascii")))


def parse_keys(config):
    if not isinstance(config, dict):
        raise ValueError
    keys = {}
    for label, value in config.items():
        sector = int(label)
        if (not 0 <= sector < 40 or str(sector) != label or
                not isinstance(value, str) or len(value) != 12):
            raise ValueError
        key = bytes.fromhex(value)
        if len(key) != 6:
            raise ValueError
        keys[sector] = key
    return keys


class State:
    def __init__(self, target):
        self.uid = target.get("nfcid1", b"")
        self.card_type = fc.classic_type(target.get("sel_res", 0))
        self.card = fc.ClassicCard(self.uid, self.card_type)
        self.section_index = None
        self.mode = None
        self.user_keys = {}
        self.user_sectors = []
        self.user_idx = 0
        self.plugins = []
        self.vi = 0
        self.verify_idx = 0
        self.plugin = None
        self.sector = 0
        self.key_idx = 0
        self.block_idx = 0
        self.pending_auth = False
        self.read_failures = 0
        self.extra_idx = 0
        self.extra_done = set()
        self.done = False
        self.finalized = False


def _auth(tag, sector, kind, key):
    reply = tag.tx(bytes([0x40, sector, 0x10 if kind == 0 else 0x11]) + key)
    return reply == b"\x40"


def _read_block(tag, block, io_error):
    reply = tag.tx(bytes([0x10, 0x30, block]))
    if len(reply) != 17 or reply[0] != 0x10:
        raise io_error("read")
    return reply[1:]


def _sector_blocks(sector):
    return (sector * 4, 3) if sector < 32 else (128 + 16 * (sector - 32), 15)


def _row(session, st, key, value):
    session.sections[st.section_index]["rows"].append((key, value))


def _run_user(tag, session, st, io_error):
    rows = session.sections[st.section_index]["rows"]
    while st.user_idx < len(st.user_sectors):
        sector = st.user_sectors[st.user_idx]
        key = st.user_keys[sector]
        start, count = _sector_blocks(sector)
        if not st.pending_auth:
            try:
                ok = _auth(tag, sector, 0, key)
            except io_error:
                rows.append((f"Сектор {sector}", "Чтение прервано · проверьте ключ и положение карты"))
                st.done = True
                finalize(session)
                return
            if not ok:
                rows.append((f"Сектор {sector}", "Чтение прервано · проверьте ключ и положение карты"))
                st.done = True
                finalize(session)
                return
            st.card.set_key(sector, 0, key)
            st.pending_auth = True
            st.block_idx = 0
        while st.block_idx < count:
            i = start + st.block_idx
            try:
                st.card.blocks[i] = _read_block(tag, i, io_error)
            except io_error:
                rows.append((f"Сектор {sector}", "Чтение прервано · проверьте ключ и положение карты"))
                st.done = True
                finalize(session)
                return
            st.block_idx += 1
        st.card.sectors.add(sector)
        rows.append((f"Сектор {sector}", f"Прочитано блоков · {count}"))
        st.user_idx += 1
        st.pending_auth = False
        st.block_idx = 0
    st.done = True
    finalize(session)


def _run_auto(tag, session, st, io_error):
    total = st.card.total_sectors
    if st.plugin is None:
        while st.vi < len(st.plugins):
            plugin = st.plugins[st.vi]
            verify = plugin.get("verify", [])
            if st.verify_idx >= len(verify):
                st.vi += 1
                st.verify_idx = 0
                continue
            sector, kind, key = verify[st.verify_idx]
            st.verify_idx += 1
            try:
                ok = _auth(tag, sector, kind, key)
            except io_error:
                raise
            if ok:
                st.plugin = plugin
                st.card.set_key(sector, kind, key)
                st.sector = 0
                st.key_idx = 0
                st.block_idx = 0
                st.pending_auth = False
                _row(session, st, "Карта", plugin["name"])
                break
        if st.plugin is None:
            st.done = True
            finalize(session)
            return

    keys = st.plugin.get("keys", [])
    while st.sector < total:
        sector = st.sector
        cand = keys[sector] if sector < len(keys) else []
        if sector in st.card.sectors or not cand:
            st.sector += 1
            st.key_idx = 0
            st.block_idx = 0
            st.pending_auth = False
            continue
        if not st.pending_auth:
            if st.key_idx >= len(cand):
                _row(session, st, f"Сектор {sector}", "Ключ не подошёл")
                st.sector += 1
                st.key_idx = 0
                st.block_idx = 0
                continue
            kind, key = cand[st.key_idx]
            try:
                ok = _auth(tag, sector, kind, key)
            except io_error:
                st.key_idx += 1
                raise
            if not ok:
                st.key_idx += 1
                continue
            st.key_idx += 1
            st.card.set_key(sector, kind, key)
            st.pending_auth = True
            st.block_idx = 0
        start, count = _sector_blocks(sector)
        while st.block_idx < count:
            i = start + st.block_idx
            try:
                st.card.blocks[i] = _read_block(tag, i, io_error)
            except io_error:
                st.pending_auth = False
                raise
            st.block_idx += 1
        trailer = start + count
        if trailer not in st.card.blocks:
            try:
                raw = bytearray(_read_block(tag, trailer, io_error))
            except io_error:
                st.pending_auth = False
                raise
            key_a = st.card.key(sector, 0)
            key_b = st.card.key(sector, 1)
            if key_b is None:
                b_candidates = [k for kind, k in cand if kind == 1]
                if len(b_candidates) == 1:
                    key_b = b_candidates[0]
            if key_a:
                raw[0:6] = key_a
            if key_b:
                raw[10:16] = key_b
            st.card.blocks[trailer] = bytes(raw)
        st.card.sectors.add(sector)
        st.sector += 1
        st.key_idx = 0
        st.block_idx = 0
        st.pending_auth = False

    extra = st.plugin.get("extra", [])
    while st.extra_idx < len(extra):
        sector, kind, key = extra[st.extra_idx]
        if (sector, kind) in st.extra_done:
            st.extra_idx += 1
            continue
        st.extra_idx += 1
        try:
            ok = _auth(tag, sector, kind, key)
        except io_error:
            raise
        if ok:
            st.card.set_key(sector, kind, key)
            st.extra_done.add((sector, kind))
    st.done = True
    finalize(session)


def finalize(session):
    st = session.state.get("classic")
    if not st or st.finalized:
        return
    st.finalized = True
    if st.section_index is not None:
        rows = session.sections[st.section_index]["rows"]
        rows.append(("Прочитано секторов", f"{len(st.card.sectors)} / {st.card.total_sectors}"))
        if st.mode == "auto" and st.plugin is None:
            rows.append(("Ключи", "Встроенные ключи Flipper не подошли"))
    memory = {i: b.hex() for i, b in st.card.blocks.items()}
    parsed = []
    if st.mode == "user":
        parsed.extend(troika(memory))
    elif st.plugin:
        try:
            parsed.extend(st.plugin["parse"](st.card) or [])
        except (IndexError, ValueError, KeyError) as e:
            parsed.append({"title": "Ошибка разбора", "rows": [(type(e).__name__, str(e))]})
    parsed.extend(fc.extra_sections(st.card))
    session.sections.extend(parsed)
    if memory:
        session.add("Дамп блоков данных", mono="\n".join(
            "%3d: %s" % (i, " ".join(b.hex().upper()[j:j + 2] for j in range(0, 32, 2)))
            for i, b in sorted(st.card.blocks.items())))
        session.sections[-1]["blocks"] = {str(i): " ".join(
            b.hex().upper()[j:j + 2] for j in range(0, 32, 2))
            for i, b in st.card.blocks.items()}


def read(tag, session, dev, target, io_error):
    st = session.state.get("classic")
    if st is None:
        active = False
        try:
            active = Path(f"/sys/class/nfc/nfc{dev}/tag_cmd_active").read_text().strip() == "1"
        except OSError:
            pass
        session.add("MIFARE Classic")
        st = State(target)
        st.section_index = len(session.sections) - 1
        session.state["classic"] = st
        if not active:
            _row(session, st, "Секторы", "TAG-CMD не активен · доступен только UID")
            st.done = True
            finalize(session)
            return
        try:
            keys = keys_for(st.uid)
        except (OSError, ValueError, RecursionError):
            _row(session, st, "Ошибка", "Проверьте формат и права файла ключей")
            st.done = True
            finalize(session)
            return
        if keys:
            st.mode = "user"
            st.user_keys = keys
            st.user_sectors = sorted(keys)
        else:
            st.mode = "auto"
            st.plugins = fc.classic_plugins(st.uid, st.card_type)
            if not st.plugins:
                _row(session, st, "Ключи", "Встроенные ключи Flipper не подошли")
                st.done = True
                finalize(session)
                return
    if st.done:
        finalize(session)
        return
    if st.mode == "user":
        _run_user(tag, session, st, io_error)
    else:
        _run_auto(tag, session, st, io_error)
