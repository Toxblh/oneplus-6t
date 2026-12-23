# SPDX-License-Identifier: GPL-3.0-or-later
import json
import subprocess
from pathlib import Path
import tempfile
import time


def save(folder, sections, name="", export=False):
    folder = Path(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = "".join(x for x in name.strip() if x.isalnum() or x in " _-")[:40]
    data = to_flipper(sections) if export else json.dumps({"version": 1, "sections": sections}, ensure_ascii=False, indent=2)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=folder,
                                     prefix=time.strftime("%Y%m%d-%H%M%S-") + (name + "-" if name else ""),
                                     suffix=".nfc" if export else ".json", delete=False) as f:
        f.write(data)
    return f.name


def load(path):
    with open(path, "rb") as f:
        raw = f.read(1048577)
    if len(raw) > 1048576 or b"\0" in raw:
        raise ValueError("Недопустимый файл или размер больше 1 МиБ")
    data = raw.decode("utf-8-sig")
    if data.startswith("Filetype: Flipper NFC device"):
        return flipper(data)
    doc = json.loads(data)
    if not isinstance(doc, dict) or doc.get("version") != 1:
        raise ValueError("Неизвестный формат")
    sections = doc.get("sections")
    if not isinstance(sections, list) or not 1 <= len(sections) <= 64:
        raise ValueError("Нет разделов или их слишком много")
    for sec in sections:
        if not isinstance(sec, dict) or not isinstance(sec.get("title"), str):
            raise ValueError("Повреждён раздел")
        rows = sec.get("rows", [])
        if not isinstance(rows, list) or len(rows) > 256 or any(
                not isinstance(r, list) or len(r) != 2 or
                not all(isinstance(x, str) for x in r) for r in rows):
            raise ValueError("Повреждены поля")
        if sec.get("mono") is not None and not isinstance(sec["mono"], str):
            raise ValueError("Повреждён дамп")
    return sections


def flipper(data):
    fields = {}
    for line in data.splitlines():
        key, sep, val = line.partition(":")
        if sep and not key.startswith("#"):
            fields[key] = val.strip()
    kind = fields.get("Device type")
    if kind not in ("Mifare Classic", "NTAG/Ultralight", "Mifare Ultralight"):
        raise ValueError("Поддерживаются Classic и Ultralight/NTAG")
    classic = kind == "Mifare Classic"
    prefix, width = ("Block ", 16) if classic else ("Page ", 4)
    memory = {}
    for i in range(256 if classic else 512):
        value = fields.get(prefix + str(i))
        if value is None:
            continue
        tokens = value.split()
        if len(tokens) != width or any(len(x) != 2 or
                (x != "??" and len(bytes.fromhex(x)) != 1) for x in tokens):
            raise ValueError("Повреждён блок %d" % i)
        memory[i] = " ".join(tokens)
    if not memory:
        raise ValueError("Нет данных памяти")
    rows = [(k, fields[k]) for k in ("Device type", "UID", "ATQA", "SAK",
                                      "Mifare Classic type") if k in fields]
    sections = [{"title": "Flipper Zero", "rows": rows}]
    if classic:
        sections.extend(troika(memory))
    if not classic:
        from nfcd import t2t_ndef, ndef_records
        payload = bytearray()
        for i in range(4, 512):
            if i not in memory or "?" in memory[i]:
                break
            payload.extend(bytes.fromhex(memory[i]))
        msg = t2t_ndef(bytes(payload))
        if msg:
            sections.append({"title": "NDEF", "rows": ndef_records(msg)})
    sections.append({"title": "Дамп памяти", "mono": "\n".join(
        "%3d: %s" % item for item in memory.items())})
    sections[0]["flipper_source"] = data
    return sections


def transport_details(first, second):
    """Run the same parser for live reads and imported Flipper blocks."""
    binary = Path(__file__).resolve().parent / "flipper" / "mosgortrans"
    data = bytes.fromhex(first) + bytes.fromhex(second)
    if len(data) != 32:
        return []
    try:
        proc = subprocess.run([str(binary)], input=data, stdout=subprocess.PIPE,
                              timeout=2, check=True)
    except (OSError, subprocess.SubprocessError):
        return []
    labels = {"Use before": "Использовать до", "Valid from": "Действует с",
              "Valid to": "Действует до", "Trip from": "Начало поездки",
              "Trip edit": "Пересадка", "Trip switch": "Смена транспорта",
              "(M) from": "Вход в метро", "Transport": "Транспорт",
              "Fare": "Тариф", "Validator": "Валидатор", "Trips": "Поездок"}
    values = {"Metro": "Метро", "Monorail": "Монорельс", "MCC": "МЦК",
              "Ground": "Наземный", "Single": "Разовый", "Unknown": "Неизвестно"}
    result = []
    for line in proc.stdout.decode("utf-8", "replace").splitlines():
        field, _, value = line.partition(": ")
        if field not in labels or not value or value == "00000":
            continue
        if value.split()[0] in {"31.12.1991", "30.12.1991", "31.12.2015",
                               "30.12.2015", "31.12.2018", "30.12.2018"}:
            continue
        result.append((labels[field], values.get(value, value)))
    return result


def troika(memory):
    """MSB-first fields per Flipper mosgortrans_util.c and Metrodroid."""
    for start, label in ((32, "Метро"), (28, "Единый"), (16, "ТАТ")):
        first = memory.get(start, "")
        if not first or "?" in first:
            continue
        header = int.from_bytes(bytes.fromhex(first), "big")
        if header >> 118 not in (0x106, 0x108, 0x10a, 0x10e, 0x110, 0x117):
            continue
        serial = (header >> 76) & 0xffffffff
        layout = (header >> 72) & 15
        variant = (header >> 67) & 31
        rows = [("Номер билета", "%010d" % serial)]
        second = memory.get(start + 1, "")
        if second and "?" not in second:
            rows.extend(transport_details(first, second))
        if layout == 14 and variant in (1, 3, 5):
            rows.append(("Кошелёк", "E%d" % variant))
            if second and "?" not in second:
                offset, width = {1: (196, 19), 3: (188, 22), 5: (167, 19)}[variant]
                body = int.from_bytes(bytes.fromhex(second), "big")
                cents = (body >> (256 - offset - width)) & ((1 << width) - 1)
                rows.append(("Баланс на момент дампа", "%d,%02d ₽" % divmod(cents, 100)))
        elif second and "?" not in second:
            trips = {6: (197, 10), 8: (168, 8), 10: (128, 8),
                     12: (166, 10), 13: (166, 10)}.get(layout)
            if layout == 14:
                trips = {2: (167, 10), 4: (169, 10), 6: (182, 7)}.get(variant)
            if trips:
                offset, width = trips
                body = int.from_bytes(bytes.fromhex(second), "big")
                count = (body >> (256 - offset - width)) & ((1 << width) - 1)
                rows.append(("Осталось поездок", str(count)))
        yield {"title": "Тройка · " + label, "rows": rows}


def hex_field(value, sizes):
    if isinstance(value, str):
        data = bytes.fromhex(value)
        if len(data) in sizes:
            return data.hex(" ").upper()
    raise ValueError("Неполные данные для экспорта")


def to_flipper(sections):
    source = sections[0].get("flipper_source")
    if isinstance(source, str):
        flipper(source)
        return source
    from nfcd import UL_PAGES
    fields = dict(sections[0].get("rows", []))
    pages = next((s["pages"] for s in sections if "pages" in s), None)
    blocks = next((s["blocks"] for s in sections if "blocks" in s), None)
    if not isinstance(pages, list) and not isinstance(blocks, dict):
        raise ValueError("Для .nfc нужен дамп Classic или NTAG/Ultralight")
    kind = "Mifare Classic" if blocks is not None else "NTAG/Ultralight"
    sak = hex_field(fields.get("SAK"), (1,))
    out = ["Filetype: Flipper NFC device", "Version: 4", "Device type: " + kind,
           "UID: " + hex_field(fields.get("UID"), (4, 7, 10)),
           "ATQA: " + hex_field(fields.get("ATQA"), (2,)), "SAK: " + sak]
    if blocks is not None:
        model, count = {"08": ("1K", 64), "88": ("1K", 64), "09": ("MINI", 20),
                        "18": ("4K", 256)}.get(sak, ("", 0))
        if not isinstance(blocks, dict) or not blocks or not set(blocks) <= set(map(str, range(count))):
            raise ValueError("Неизвестная разметка Classic")
        out.extend(["Mifare Classic type: " + model, "Data format version: 2"])
        for i in range(count):
            val = hex_field(blocks[str(i)], (16,)) if str(i) in blocks else " ".join(["??"] * 16)
            out.append(f"Block {i}: {val}")
    else:
        meta = next((dict(s["rows"]) for s in sections if s["title"] == "MIFARE Ultralight / NTAG"), {})
        model = meta.get("Тип")
        if model not in UL_PAGES or len(pages) != UL_PAGES[model]:
            raise ValueError("Для экспорта нужен полный дамп известной модели NTAG/Ultralight")
        out.extend(["Data format version: 2", "NTAG/Ultralight type: " + model,
                    "# Signature, counters and flags unavailable; placeholders only",
                    "Signature: " + bytes(32).hex(" "),
                    "Mifare version: " + hex_field(meta.get("GET_VERSION"), (8,))])
        for i in range(3):
            out.extend([f"Counter {i}: 0", f"Tearing {i}: 00"])
        out.extend([f"Pages total: {len(pages)}", f"Pages read: {len(pages)}"])
        out.extend(f"Page {i}: {hex_field(page, (4,))}" for i, page in enumerate(pages))
        out.append("Failed authentication attempts: 0")
    return "\n".join(out) + "\n"


def library(folder):
    for path in sorted(Path(folder).glob("*"), reverse=True):
        if path.suffix in (".json", ".nfc") and path.is_file() and not path.is_symlink():
            yield path
