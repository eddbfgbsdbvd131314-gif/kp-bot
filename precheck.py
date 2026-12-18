"""Мгновенная проверка находки внутри бота: сразу отсекает явно невыгодное.

Не заменяет проверку Claude: ставит только «не бери» по жёстким признакам,
остальное уходит на подробную проверку.
"""
import re
import statistics

import config
from kp_filters import find_stop_matches, normalize_text

MIN_PROFIT_EUR = 1500 / config.RSD_PER_EUR  # норма Марка: от 1500 дин с вещи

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
    """Цена быстрой продажи: середина нижней половины цен минус 10%."""
    q3 = statistics.quantiles(prices, n=4)[2]
    kept = sorted(p for p in prices if p >= q3 * 0.45)
    return statistics.median(kept[:max(1, len(kept) // 2)]) * 0.9


def check(title: str, text: str, buy: float, others: list[float], battery: int | None) -> tuple[str | None, int]:
    """Возвращает (причина «не бери» или None, прибыль при быстрой продаже в динарах)."""
    sell = quick_sale(others)
    worn = battery is not None and battery < config.BATTERY_MIN_PCT
    profit = sell - buy - config.SHIPPING_EUR - (config.BATTERY_REPLACE_EUR if worn else 0)
    din = round(profit * config.RSD_PER_EUR / 100) * 100
    bad = find_stop_matches(f"{title}\n{text}")
    if bad:
        return f"В описании: «{bad[0]}».", din
    if _ON_ORDER.search(normalize_text(text)):
        return "Вещи нет в наличии, её везут под заказ.", din
    if profit < MIN_PROFIT_EUR:
        extra = f", батарея {battery}% и её менять" if worn else ""
        left = f"прибыль всего ~{din} дин" if din > 0 else "прибыли нет"
        return f"Быстро продать можно за ~{sell:.0f} €{extra}: {left}.", din
    return None, din
