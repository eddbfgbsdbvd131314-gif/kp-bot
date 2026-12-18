"""Определение точной модели по заголовку объявления.

Каждая функция получает нормализованный заголовок (латиница, нижний регистр)
и возвращает ключ модели, например «iPhone 15 Pro 256GB», или None, если
модель определить однозначно нельзя. Объявления с None не участвуют
ни в медиане, ни в уведомлениях: лучше пропустить, чем сравнить не с тем.
"""
import re

_STORAGE = re.compile(r"(?<!\d)(64|128|256|512)\s*(?:gb|g|gigabajt\w*)?(?!\d)|(?<!\d)(1|2)\s*tb\b")


def _storage(t: str) -> str | None:
    found = set()
    for m in _STORAGE.finditer(t):
        found.add(f"{m.group(1)}GB" if m.group(1) else f"{m.group(2)}TB")
    return found.pop() if len(found) == 1 else None  # 0 или несколько объёмов — неясно


# ---------- iPhone 13 и новее ----------

_IPHONE = re.compile(r"\b(?:iphone|ip|ajfon)\s*(1[3-9])\s*(e\b|pro\s*max|promax|pro|plus|mini)?")
_IPHONE_AIR = re.compile(r"\biphone\s*(?:17\s*)?air\b")


def iphone(t: str) -> str | None:
    if _IPHONE_AIR.search(t):
        model = "Air"
    else:
        ms = _IPHONE.findall(t)
        if not ms or len({m[0] for m in ms}) > 1:  # несколько моделей в одном объявлении
            return None
        nums = set(re.findall(r"(?<![\d.,])(1[3-9])(?![\d.,%])(?!\s*(?:mm|dana|meseci|god|h\b|sati|min))", t))
        if len(nums) > 1:  # «iPhone 13 14 15» — перечень моделей
            return None
        num, suf = ms[0]
        suf = re.sub(r"\s+", " ", suf).replace("promax", "pro max").strip()
        model = f"{num} {suf.title()}".strip() if suf != "e" else f"{num}e"
    st = _storage(t)
    return f"iPhone {model} {st}" if st else None


# ---------- iPad ----------

_CHIP = re.compile(r"\b(m[1-5])\b")


def ipad(t: str) -> str | None:
    if "ipad" not in t:
        return None
    line = "Pro" if re.search(r"ipad\s*pro", t) else "Air" if re.search(r"ipad\s*air", t) else \
        "mini" if re.search(r"ipad\s*mini", t) else ""
    chip = _CHIP.search(t)
    if not chip and re.search(r"\ba16\b", t) and line == "":
        t += " 11 gen"  # iPad (A16) = 11-е поколение
    if not chip and re.search(r"\ba17\s*pro\b", t) and line == "mini":
        t += " 7 gen"  # iPad mini (A17 Pro) = 7-е поколение
    gen = re.search(r"(\d{1,2})\s*\.?\s*(?:th\s*)?(?:gen\w*|generacij\w*)", t)
    if chip:
        size = ""
        if line in ("Pro", "Air"):
            s = re.search(r"\b(11|12[.,]9|13)\s*(?:\"|inc\w*|in\b|col\w*)?", t)
            size = f' {s.group(1).replace(",", ".")}"' if s else ""
        ident = chip.group(1).upper() + size
    elif gen:
        ident = f"gen {gen.group(1)}"
    else:
        n = re.search(r"ipad\s*(?:air|mini)?\s*(\d{1,2})\b", t)
        if not n or line == "Pro":
            return None
        v = int(n.group(1))
        ok = (line == "" and 5 <= v <= 11) or (line == "Air" and 2 <= v <= 5) or (line == "mini" and 2 <= v <= 7)
        if not ok:
            return None
        ident = f"gen {v}"
    st = _storage(t)
    return f"iPad {line} {ident} {st}".replace("  ", " ") if st else None


# ---------- MacBook ----------

def macbook(t: str) -> str | None:
    if "macbook" not in t:
        return None
    lines = {name for pat, name in ((r"macbook\s*pro", "Pro"), (r"macbook\s*air|\bair\b", "Air"),
                                    (r"macbook\s*neo|\bneo\b", "Neo")) if re.search(pat, t)}
    if len(lines) != 1:
        return None
    line = lines.pop()
    if line == "Neo":
        st = _storage(t)
        return f"MacBook Neo {st}" if st else None
    chips = set(re.findall(r"\b(m[1-5](?:\s*(?:pro|max))?)\b", t))
    if len(chips) != 1:  # Intel или несколько чипов в заголовке
        return None
    chip = re.sub(r"\s+", " ", chips.pop()).title().replace("M", "M", 1)
    if line == "Air" and ("Pro" in chip or "Max" in chip):
        return None
    st = _storage(t)
    if not st:  # без объёма SSD цены разбросаны слишком сильно
        return None
    size = re.search(r"\b(13|14|15|16)(?:[.,]\d)?\s*(?:\"|”|inc\w*|in\b|col\w*|')?", t)
    return f"MacBook {line} {chip}" + (f' {size.group(1)}"' if size else "") + f" {st}"


# ---------- AirPods ----------

def airpods(t: str) -> str | None:
    if "airpods" not in t and "air pods" not in t:
        return None
    t = t.replace("air pods", "airpods")
    if len(re.findall(r"airpods", t)) > 1:  # «AirPods Pro 3 / AirPods 5» — перечень
        return None
    if re.search(r"airpods\s*max", t):
        return "AirPods Max 2" if re.search(r"airpods\s*max\s*2\b", t) else "AirPods Max"
    m = re.search(r"airpods\s*pro\s*(\d)?", t)
    if m:
        gen = m.group(1) or ("2" if re.search(r"\b2\.?\s*gen|usb\s*-?c|type\s*-?c", t) else "1")
        return f"AirPods Pro {gen}"
    m = re.search(r"airpods\s*(\d)\b|(\d)\.?\s*(?:gen\w*|generacij\w*)", t)
    if not m:
        return None
    gen = m.group(1) or m.group(2)
    if gen == "4":
        return "AirPods 4 ANC" if re.search(r"\banc\b|noise|aktivn\w*\s+poni", t) else "AirPods 4"
    if gen == "5":
        return "AirPods 5"
    return f"AirPods {gen}" if gen in ("2", "3") else None


# ---------- Apple Watch ----------

def apple_watch(t: str) -> str | None:
    if not re.search(r"apple\s*watch|iwatch", t):
        return None
    if m := re.search(r"ultra\s*(\d)?", t):
        line = f"Ultra {m.group(1) or '1'}"
    elif m := re.search(r"\bse\s*(\d)?\b", t):
        line = f"SE {m.group(1) or ''}".strip()
    elif m := re.search(r"(?:series|serij\w*|serie|\bs|watch)\s*(\d{1,2})\b", t):
        line = f"Series {m.group(1)}"
    else:
        return None
    size = re.search(r"\b(38|40|41|42|44|45|46|49)\s*mm", t)
    return f"Apple Watch {line}" + (f" {size.group(1)}mm" if size else "") if size or "Ultra" in line else None


# ---------- Dyson ----------

def dyson(t: str) -> str | None:
    if "dyson" not in t:
        return None
    products = set(re.findall(r"airwrap|supersonic|corrale|airstrait|gen\s*5|\bv\s*(?:1[0-6]|[78])\b", t))
    if len(products) > 1:  # «Airwrap / Airstrait / Corrale» — перечень
        return None
    if "airwrap" in products and re.search(r"\bht\s*0?1\b", t):  # HT01 — это Airstrait, заголовок ошибочный
        return None
    for pat, name in (
        (r"airwrap", "Dyson Airwrap"), (r"supersonic\s*nural", "Dyson Supersonic Nural"),
        (r"supersonic", "Dyson Supersonic"), (r"corrale", "Dyson Corrale"), (r"airstrait", "Dyson Airstrait"),
        (r"gen\s*5", "Dyson Gen5"), (r"\bv\s*(1[0-6]|[78])\b", None),
    ):
        m = re.search(pat, t)
        if m:
            return name or f"Dyson V{m.group(1)}"
    return None


# ---------- Консоли ----------

def playstation(t: str) -> str | None:
    gens = set(re.findall(r"\b(?:ps\s*|playstation\s*|plejstejsn\s*)([2-5])\b", t))
    if len(gens) > 1:  # «PS3, PS4 PRO, PS5» — магазин перечисляет всё подряд
        return None
    digital = bool(re.search(r"digital\w*|bez\s+(?:disk|cd|citac)", t))
    disc = bool(re.search(r"\bdis[ck]\b|\bcd\b|blu-?ray|sa\s+citac\w*", t))
    if digital and disc:
        return None
    if re.search(r"\bslim\b", t) and re.search(r"\bpro\b", t):
        return None
    if re.search(r"\b(?:ps\s*5|playstation\s*5|plejstejsn\s*5)\b", t):
        if re.search(r"\bpro\b", t):
            return "PS5 Pro"
        kind = "Slim" if "slim" in t else "Fat"
        return f"PS5 {kind} {'Digital' if digital else 'Disk'}"
    if re.search(r"\b(?:ps\s*4|playstation\s*4|plejstejsn\s*4)\b", t):
        return "PS4 Pro" if re.search(r"\bpro\b", t) else "PS4 Slim" if "slim" in t else "PS4"
    return None


def xbox(t: str) -> str | None:
    if "xbox" not in t:
        return None
    if re.search(r"series\s*x|\bxsx\b", t):
        return "Xbox Series X"
    if re.search(r"series\s*s|\bxss\b", t):
        return "Xbox Series S 1TB" if re.search(r"1\s*tb", t) else "Xbox Series S"
    if re.search(r"one\s*x\b", t):
        return "Xbox One X"
    if re.search(r"one\s*s\b", t):
        return "Xbox One S"
    if re.search(r"xbox\s*one\b", t):
        return "Xbox One"
    return None


def nintendo(t: str) -> str | None:
    t = re.sub(r"\bswi(?:tc|c|t)h\b", "switch", t)  # Swich, Swith
    if "switch" not in t:
        return None
    kinds = {k for pat, k in ((r"switch\s*2\b", "2"), (r"\boled\b", "oled"), (r"\blite\b", "lite")) if re.search(pat, t)}
    if len(kinds) > 1:  # «Switch 2 / Switch OLED» — магазин перечисляет модели
        return None
    if re.search(r"switch\s*2\b", t):
        return "Switch 2"
    if "oled" in t:
        return "Switch OLED"
    if "lite" in t:
        return "Switch Lite"
    return "Switch"


def steam_deck(t: str) -> str | None:
    if not re.search(r"steam\s*deck", t):
        return None
    kind = "OLED" if "oled" in t else "LCD"
    st = _storage(t)
    return f"Steam Deck {kind} {st}" if st else None


def controller(t: str) -> str | None:
    if re.search(r"dualsense\s*edge|\bedge\b", t) and "dualsense" in t:
        return "DualSense Edge"
    if re.search(r"dual\s*sense|ps\s*5\s*(?:dzojstik|kontroler|joystick)", t):
        return "DualSense"
    if re.search(r"dual\s*shock\s*4|ps\s*4\s*(?:dzojstik|kontroler|joystick)", t):
        return "DualShock 4"
    if re.search(r"xbox.*elite|elite.*xbox", t):
        return "Xbox Elite"
    if re.search(r"xbox", t) and re.search(r"dzojstik|kontroler|joystick|controller|dzoistik", t):
        return "Xbox Controller"
    if re.search(r"pro\s*controller|pro\s*kontroler", t) and "switch" in t:
        return "Switch Pro Controller"
    if re.search(r"joy\s*-?\s*con", t):
        return "Joy-Con (par)" if re.search(r"\bpar\b|\b2\s*kom|\b2\s*x\b|\bx\s*2\b|komplet|levi\s+i\s+desni", t) else None
    return None


CLASSIFIERS = {
    "iphone": iphone, "ipad": ipad, "macbook": macbook, "airpods": airpods,
    "apple_watch": apple_watch, "dyson": dyson, "playstation": playstation,
    "xbox": xbox, "nintendo": nintendo, "steam_deck": steam_deck, "controller": controller,
}
