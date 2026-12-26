"""Мгновенная проверка находки внутри бота: сразу отсекает явно невыгодное.

Не заменяет проверку Claude: ставит только «не бери» по жёстким признакам,
остальное уходит на подробную проверку.
"""
import re
import statistics

import config
from kp_filters import find_stop_matches, normalize_text

MIN_PROFIT_EUR = 1500 / config.RSD_PER_EUR  # меньше этого с вещи не стоит возни
GOOD_PROFIT_EUR = 25.0   # столько Марку достаточно (25–30 €)
MAX_HAGGLE = 0.15        # на сколько реально сторговаться
WORN_BATTERY_EUR = 20.0  # настолько дешевле уходит iPhone с батареей ниже 80% без замены

# Обмен — не дефект: продавец просто согласен и на деньги, и на обмен
_NOT_A_DEFECT = re.compile(r"^(?:zamena\s+za|menjam)$")

_ON_ORDER = re.compile(
    r"\b(?:po\s+porudzbin\w*|po\s+narudzb\w*|narucuj\w*\s+(?:po|se)|nije\s+na\s+stanju|nisu\s+na\s+stanju|"
    r"(?:rok\s+)?isporuk\w*\s*(?:je|:|od)?\s*\d{1,2}\s*(?:-|–|do)\s*\d{1,2}\s*(?:radnih\s+)?dana)\b")


def full_description(data, ad_id: str) -> str:
    """Самое длинное описание именно этого объявления из JSON страницы (без похожих объявлений)."""
    best = ""

    def walk(node):
        nonlocal best
        if isinstance(node, dict):
            if str(node.get("id") or node.get("adId") or node.get("ad_id") or "") == ad_id:
                for k, v in node.items():
                    if isinstance(v, str) and "desc" in k.lower() and len(v) > len(best):
                        best = v
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(data)
    best = re.sub(r"<(?:br|/p|/li|/div)[^>]*>", "\n", best, flags=re.I)
    return re.sub(r"<[^>]+>|&nbsp;", " ", best).strip()


# Снимок страницы для Claude (репозиторий публичный: без телефонов, имён, адресов, фото)
_PRIVATE = re.compile(r"phone|tel(?!evision)|mail|addr|adres|\bip\b|token|avatar|photo|image|img|"
                      r"lat|lng|lon\b|street|ulica|name|contact|kontakt|secret|hash", re.I)
_TITLE_KEYS = ("name", "title", "adName")
_PUBLIC = re.compile(r"location|city|grad|mesto|categor|group|condition|currency|status", re.I)


_PHONE = re.compile(r"(?<![\w.])\+?\d[\d ()/.-]{7,}\d")


def hide_phones(text: str) -> str:
    """Номера телефонов из свободного текста (описание, «о себе») в публичный репозиторий не пишем."""
    return _PHONE.sub(lambda m: m.group(0) if re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}\.?", m.group(0)) else "[номер скрыт]", text)


def _scalars(node: dict, keep_title: bool) -> dict:
    out = {}
    for k, v in node.items():
        if isinstance(v, bool) or isinstance(v, (int, float)) or (isinstance(v, str) and v.strip()):
            if _PRIVATE.search(k) and not _PUBLIC.search(k) and not (keep_title and k in _TITLE_KEYS):
                continue
            out[k] = hide_phones(v[:300]) if isinstance(v, str) else v
    return out


def page_snapshot(data, ad_id: str) -> dict:
    """Поля объявления и продавца со страницы (город, доставка, просмотры, отзывы, дата регистрации)."""
    ad, nested, users = {}, {}, []
    user_id = None

    def find_ad(node):
        nonlocal ad, nested, user_id
        if isinstance(node, dict):
            if str(node.get("id") or node.get("adId") or node.get("ad_id") or "") == ad_id:
                cand = _scalars(node, keep_title=True)
                if len(cand) > len(ad):
                    ad = cand
                    nested = {k: _scalars(v, bool(_PUBLIC.search(k))) for k, v in node.items() if isinstance(v, dict)}
                    nested = {k: v for k, v in nested.items() if v}
                    user_id = _first_val(node, "userId", "user_id", "ownerId")
            for v in node.values():
                find_ad(v)
        elif isinstance(node, list):
            for v in node:
                find_ad(v)

    def find_user(node):
        if isinstance(node, dict):
            if user_id is not None and str(node.get("id") or node.get("userId") or "") == str(user_id) \
                    and str(node.get("id") or "") != ad_id:
                u = _scalars(node, False)
                if u and u not in users:
                    users.append(u)
            for v in node.values():
                find_user(v)
        elif isinstance(node, list):
            for v in node:
                find_user(v)

    find_ad(data)
    if user_id is not None:
        find_user(data)
    for k in [k for k in ad if "desc" in k.lower()]:
        del ad[k]  # полное описание хранится отдельно
    return {"ad": ad, "ad_parts": nested, "seller": users[:3]}


def _first_val(d: dict, *keys):
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def quick_sale(prices: list[float]) -> float:
    """Цена быстрой продажи: середина нижней половины цен минус 5% на торг."""
    q3 = statistics.quantiles(prices, n=4)[2]
    kept = sorted(p for p in prices if p >= q3 * 0.45)
    return statistics.median(kept[:max(1, len(kept) // 2)]) * 0.95


def _context(text: str, word: str) -> str:
    """Несколько слов вокруг найденного, чтобы было видно, о чём речь."""
    t = normalize_text(text)
    i = t.find(word)
    if i < 0:
        return word
    left, right = t[max(0, i - 25):i], t[i + len(word):i + len(word) + 25]
    return " ".join((left.partition(" ")[2] if i > 25 else left).split() + word.split() + right.rpartition(" ")[0].split())


def check(title: str, text: str, buy: float, others: list[float], battery: int | None) -> dict:
    """skip — причина «не бери» или None; din — прибыль; haggle — до какой цены торговаться, €."""
    worn = battery is not None and battery < config.BATTERY_MIN_PCT
    sell = quick_sale(others) - (WORN_BATTERY_EUR if worn else 0)
    profit = sell - buy - config.SHIPPING_EUR
    target = int((sell - config.SHIPPING_EUR - GOOD_PROFIT_EUR) // 5 * 5)
    res = {"skip": None, "din": round(profit * config.RSD_PER_EUR / 100) * 100, "sell": round(sell),
           "haggle": target if buy * (1 - MAX_HAGGLE) <= target < buy else None}
    full = f"{title}\n{text}"
    bad = [w for w in find_stop_matches(full) if not _NOT_A_DEFECT.match(w)]
    if bad:
        res["skip"] = f"В описании: «{_context(full, bad[0])}»."
    elif _ON_ORDER.search(normalize_text(text)):
        res["skip"] = "Вещи нет в наличии, её везут под заказ."
    elif profit < MIN_PROFIT_EUR and not res["haggle"]:
        bat = f" (батарея {battery}%)" if worn else ""
        res["skip"] = (f"Продать можно примерно за {res['sell']} €{bat}. Чтобы заработать {GOOD_PROFIT_EUR:.0f} €, "
                       f"покупать надо за {target} €, столько вряд ли уступят.")
    return res
