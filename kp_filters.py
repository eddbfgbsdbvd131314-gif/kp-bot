import re
import unicodedata

# --- Нормализация текста: кириллица -> латиница, без диакритики ---
_CYR = dict(zip("абвгдђежзијклљмнњопрстћуфхцчџш",
    ["a","b","v","g","d","dj","e","z","z","i","j","k","l","lj","m","n","nj","o","p","r","s","t","c","u","f","h","c","c","dz","s"]))
_CYR.update({"й": "j", "ы": "i", "э": "e", "ю": "ju", "я": "ja", "ь": "", "ъ": ""})

def normalize_text(text: str) -> str:
    t = text.lower().replace("đ", "dj")
    t = "".join(_CYR.get(ch, ch) for ch in t)
    t = unicodedata.normalize("NFKD", t)
    return "".join(ch for ch in t if not unicodedata.combining(ch))

# После normalize_text все паттерны пишутся только ASCII (s вместо š, c вместо č/ć)
_DEF = r"(?:ostecenj\w*|mana|ogrebotin\w*|naprslin\w*|pukotin\w*|udar\w*|defekt\w*|linij\w*|flek\w*)"
_SEP = r"(?:\s*(?:,|i|ni|/)\s*)"
G = r"[^,.;!?\n]"   # не перескакивать через границу фразы

KP_SAFE_PHRASES = tuple(re.compile(p) for p in (
    r"\b(?:icloud|iklaud)\s*(?:free|clean|cist\w*|odjavljen\w*)\b",
    r"\b(?:odjavljen\w*|izlogovan\w*)\s+(?:sa\s+|iz\s+)?(?:icloud|iklaud)\w*",
    r"\bbez\s+(?:icloud|iklaud)\w*(?:\s+(?:naloga|lozinke|zakljucavanja))?",
    rf"\b(?:face\s*id|true\s*tone)(?:\s+i\s+(?:face\s*id|true\s*tone))?\s+(?:radi|rade|ispravan|ok|working|funkcionis\w*)\b",
    rf"\b(?:bez|nema)\s+{_DEF}(?:{_SEP}{_DEF})*",          # bez ogrebotina i naprslina
    rf"\b{_DEF}(?:{_SEP}{_DEF})*\s+nema\b",                 # ogrebotina nema
    r"\bbez\s+(?:ulaganja|kvara)\b",
    # «bez stick drifta», «nema drifta», «ne driftuje»
    r"\b(?:bez|nema\w*|nikakv\w*|nije|ne)\s+(?:\w+\s+){0,2}drift\w*",
    # копия чека или гарантии — не подделка
    r"\bkopij\w*\s+(?:\w+\s+)?(?:fiskaln\w*|racun\w*|garan\w*)",
    r"\b(?:fiskaln\w*|racun\w*|garan\w*)\s+(?:\w+\s+)?kopij\w*",
    r"\b(?:nema|nisu|ne\s+prodajem)\s+(?:\w+\s+)?(?:kopij\w*|replik\w*)",
    r"\bnije\s+(?:razbijen\w*|naprs\w*|menjan\w*|otvaran\w*|popravljan\w*|zakljucan\w*|kopija|replika|fake|refurbished|pokvaren\w*)",
    r"\bnikad\s+(?:otvaran|popravljan|servisiran|menjan)\w*",
    r"\b(?:kutija|punjac|maska)\s+(?:ide\s+uz|u\s+kompletu|ima)\b",
    r"\bsifra\s+(?:artikla|proizvoda|oglasa)\b",            # магазинный артикул
))

KP_STOP_PATTERNS = tuple(re.compile(p) for p in (
    # Блокировки
    rf"\b(?:icloud|iklaud)\b{G}{{0,20}}\b(?:lock\w*|zakljucan\w*|lozink\w*|sifr\w*|blokiran\w*)",
    rf"\b(?:zakljucan\w*|blokiran\w*){G}{{0,20}}\b(?:icloud|iklaud)\b",
    r"\b(?:icloud\s*lock\w*|mdm|sim\s*lock\w*|zakljucan\w*|radi\s+samo\s+(?:na|za)\s+\w+)\b",
    r"\b(?:na\s+sifru|zaboravljen\w*\s+sifr\w*)\b",
    # Face ID / True Tone — в обоих порядках слов
    rf"\b(?:face\s*id|true\s*tone)\b{G}{{0,15}}\b(?:ne\s+radi|ne\s+funkcionis\w*|nema|neispravan)\b",
    rf"\b(?:ne\s+radi|nema|bez){G}{{0,15}}\b(?:face\s*id|true\s*tone)\b",
    # Экран / железо
    r"\b(?:razbijen\w*|naprs\w*|napuk\w*|puk(?:ao|lo|la|li|nut\w*)|pukotin\w*|linij\w*|flek\w*|ghost\s*touch|ne\s+pali|ne\s+puni|nema\s+mrez\w*)\b",
    r"\b(?:za\s+delove|na\s+delove|neisprav\w*|pokvaren\w*|kvar\w*|pao\s+u\s+vodu|bio\s+u\s+vodi)\b",
    r"\b(?:zamen\w*|menjan\w*)\s+(?:ekran\w*|displej\w*|kucist\w*)\b",
    r"\b(?:neoriginal\w*|nepoznat\w*\s+del\w*)\b",
    # Общие поломки и консоли / джойстики
    r"\bne\s+radi\b|\bosim\s+(?:kamer\w*|mikrofon\w*|zvucnik\w*|face|wi-?fi|bluetooth|tastatur\w*)",
    r"\b(?:banovan\w*|ban\s+(?:na|naloga)|drift\w*|ne\s+cita\w*|pregreva\w*|plavo\s+svetl\w*|ne\s+puni|ne\s+ukljucuje)\b",
    # Подделки
    r"(?:\b1\s*:\s*1\b|master\s*cop\w*|high\s*cop\w*|\baaa\b|\bpremium\s+kopij\w*|\bkineski\b|\bclone\b)",
    # Копии, обмен, резерв
    r"\b(?:kopij\w*|replik\w*|fake|refurbished|menjam|zamena\s+za|rezervisan\w*|kapara)\b",
))

def find_stop_matches(text, stop=KP_STOP_PATTERNS, safe=KP_SAFE_PHRASES):
    t = normalize_text(text)
    for p in safe:
        t = p.sub(" ", t)
    return [m.group(0).strip() for p in stop if (m := p.search(t))]

# --- Цена: возвращает (сумма, валюта) ---
def parse_kp_price(value, default_currency="EUR", rsd_threshold=5000.0):
    if value is None or value == "":
        return None, None
    if isinstance(value, (int, float)):
        return float(value), default_currency
    s = str(value).lower().replace("\xa0", " ")
    if re.search(r"din|rsd|дин", s):
        cur = "RSD"
    elif re.search(r"€|eur|евр", s):
        cur = "EUR"
    else:
        cur = None
    s = re.sub(r"[^\d.,]", "", s)
    if not s:
        return None, None
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        s = s.replace("." if dec == "," else ",", "").replace(dec, ".")
    else:
        sep = "," if "," in s else "." if "." in s else None
        if sep:
            parts = s.split(sep)
            # 45.000 / 1.200.000 -> разделитель тысяч; 350,50 -> десятичный
            if len(parts) > 2 or len(parts[-1]) == 3:
                s = "".join(parts)
            else:
                s = s.replace(sep, ".")
    try:
        amount = float(s)
    except ValueError:
        return None, None
    if cur is None:
        # Валюта не указана: телефон за 5000+ — это динары, а не евро
        cur = "RSD" if amount >= rsd_threshold else default_currency
    return amount, cur

def to_eur(amount, currency, rsd_per_eur=117.0):
    return amount / rsd_per_eur if currency == "RSD" else amount
