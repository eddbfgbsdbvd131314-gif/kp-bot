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
