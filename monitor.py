"""Мониторинг KupujemProdajem: шлёт в Telegram объявления заметно ниже рынка.

Запускается по расписанию (GitHub Actions). Состояние (уже виденные объявления)
хранится в seen.json рядом со скриптом.
"""
import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import config
import precheck
from variants import CLASSIFIERS
from kp_filters import find_stop_matches, normalize_text, parse_kp_price, to_eur

BASE = "https://www.kupujemprodajem.com"
STATE_FILE = Path(__file__).with_name("seen.json")
ALERTS_FILE = Path(__file__).with_name("alerts.json")  # последние находки, их читает Claude
ALERTS_KEEP = 200
STATUS_FILE = Path(__file__).with_name("status.json")  # здоровье бота
NEW_IDS_FILE = Path(__file__).with_name("new_ids.txt")  # находки этого запуска (в git не попадает)
VERDICTS_DIR = Path(__file__).with_name("verdicts")
PAGES_DIR = Path(__file__).with_name("pages")  # снимки страниц находок для проверки Claude
FAILS_BEFORE_WARNING = 3  # столько пустых запусков подряд считаем поломкой


class Blocked(Exception):
    """KP отказал (403/429): прекращаем запуск и не стучимся дальше."""
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


# ---------- загрузка ----------

def http_get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "sr,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def search_url(query: str, page: int = 1, category_id=23, group_id=489) -> str:
    # 23 = Mobilni telefoni, 489 = Apple iPhone
    params = {"keywords": query, "order": "posted desc", "page": page}
    if category_id:
        params["categoryId"] = category_id
    if group_id:
        params["groupId"] = group_id
    return f"{BASE}/pretraga?{urllib.parse.urlencode(params)}"


def extract_next_data(html: str):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    return json.loads(m.group(1)) if m else None


def _first(d: dict, *keys):
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def _walk_ads(node, out: list):
    """Рекурсивно ищет в JSON объекты, похожие на объявления."""
    if isinstance(node, dict):
        ad_id = _first(node, "id", "adId", "ad_id")
        title = _first(node, "name", "title", "adName")
        price = _first(node, "price", "priceValue", "price_value")
        if ad_id and isinstance(title, str) and price is not None:
            out.append(node)
        for v in node.values():
            _walk_ads(v, out)
    elif isinstance(node, list):
        for v in node:
            _walk_ads(v, out)


def parse_ads(html: str) -> list[dict]:
    data = extract_next_data(html)
    if data is None:
        return []
    # Структура KP (проверено 17.12.2026): props.initialReduxState.adNavigation.byId
    try:
        raw = list(data["props"]["initialReduxState"]["adNavigation"]["byId"].values())
    except (KeyError, TypeError, AttributeError):
        raw = []
    if not raw:  # KP поменял вёрстку — ищем объявления по всему JSON
        _walk_ads(data, raw)

    ads, seen_ids = [], set()
    for a in raw:
        ad_id = str(_first(a, "id", "adId", "ad_id"))
        if ad_id in seen_ids:
            continue
        seen_ids.add(ad_id)
        if _first(a, "type", "ad_type") not in (None, "sell"):  # «kupujem» = покупка, не продажа
            continue
        currency = str(_first(a, "currencyAcronym", "currency") or "").lower()
        price = _first(a, "priceNumber", "price")
        amount, cur = parse_kp_price(f"{price} {currency}")
        if amount is None or amount <= 0:  # «Dogovor», «Kontakt» и т.п.
            continue
        url = _first(a, "adUrl", "url", "link", "href") or f"/oglas/{ad_id}"
        if url.startswith("/"):
            url = BASE + url
        ads.append({
            "id": ad_id,
            "title": str(_first(a, "name", "title", "adName")),
            "description": str(_first(a, "descriptionSnippetDecoded", "description", "text") or ""),
            "condition": str(_first(a, "conditionId", "condition") or ""),
            "price_eur": round(to_eur(amount, cur, config.RSD_PER_EUR), 2),
            "price_text": f"{amount:,.0f} {cur}".replace(",", "."),
            "url": url,
        })
    return ads


# ---------- оценка ----------

_ACCESSORY = re.compile(config.ACCESSORY)


def classify(ad: dict, fam: dict) -> str | None:
    """Точная модель товара или None, если это не товар / модель неясна."""
    t = normalize_text(ad["title"])
    if not fam.get("accessory_ok") and _ACCESSORY.search(t):
        return None
    if fam.get("exclude") and re.search(fam["exclude"], t):
        return None
    if find_stop_matches(f"{ad['title']} {ad['description']}"):
        return None
    if ad.get("condition") not in (None, "", "new", "as-new", "used"):  # «oštećeno» и т.п.
        return None
    key = CLASSIFIERS[fam["kind"]](t)
    if not key:
        return None
    # Новые (запечатанные) и б/у сравниваем отдельно: у них разные цены
    is_new = ad.get("condition") == "new" or (
        re.search(r"\bvakum\w*|\bneotpakovan\w*|\bzapakovan\w*|\bnov[oa]?\b", t)
        and not re.search(r"\bkao\s+nov|\bskoro\s+nov|\bpolovn", t))
    return f"{key} · новый" if is_new else key


_BH = re.compile(r"(?:\b(?:bh|bat\w*|kapacitet\w*|health)\D{0,25}(\d{2,3})(?!\d)\s*(?:%|posto|procen\w*)?"
                 r"|(\d{2,3})\s*%\s*(?:bh|bat\w*|health|kapacitet\w*))")


def battery_health(text: str) -> int | None:
    """Ищет «bh 87%», «87% baterija», «baterija maksimalni kapacitet 76%»."""
    m = _BH.search(normalize_text(text))
    if not m:
        return None
    v = int(m.group(1) or m.group(2))
    return v if 50 <= v <= 100 else None


def robust_median(prices: list[float]) -> float | None:
    """Медиана без мусора: отбрасываем цены ниже 45% от верхнего квартиля
    (запчасти, подделки, «цена 1 €»), которые иначе тянут медиану вниз."""
    if len(prices) < config.MIN_SAMPLE:
        return None
    q3 = statistics.quantiles(prices, n=4)[2]
    kept = [p for p in prices if p >= q3 * 0.45]
    return statistics.median(kept) if len(kept) >= config.MIN_SAMPLE else None


def evaluate(ad: dict, median: float, fam: dict) -> dict | None:
    buy = ad["price_eur"]
    if buy < median * fam.get("min_ratio", 0.5):  # слишком дёшево: запчасть, подделка или обман
        return None
    discount = (1 - buy / median) * 100
    sell = median * config.MARKET_HAIRCUT
    profit = sell * (1 - config.SELL_FEE_PCT) - config.SHIPPING_EUR - buy - buy * config.RISK_BUFFER_PCT
    bh = battery_health(f"{ad['title']} {ad['description']}") if fam.get("battery") else None
    if bh is not None and bh < config.BATTERY_MIN_PCT:
        profit -= config.BATTERY_REPLACE_EUR  # под перепродажу батарею придётся менять
    if discount >= fam["min_discount"] and profit >= fam["min_profit"]:
        return {"discount": discount, "profit": profit, "sell": sell, "bh": bh}
    return None


# ---------- Telegram ----------

def _clean_token(raw: str | None) -> str | None:
    """Достаёт токен, даже если в секрет вставили всю ссылку, слово bot или пробелы."""
    if not raw:
        return None
    m = re.search(r"\d{6,}:[A-Za-z0-9_-]{30,}", raw)
    return m.group(0) if m else raw.strip()


def _clean_chat_id(raw: str | None) -> str | None:
    if not raw:
        return None
    m = re.search(r"-?\d{5,}", raw)
    return m.group(0) if m else raw.strip()


def tg_call(method: str, **params) -> dict:
    """Вызов Telegram. HTTPError пробрасывается; без секретов только печатает."""
    token = _clean_token(os.environ.get("TELEGRAM_TOKEN"))
    chat = _clean_chat_id(os.environ.get("TELEGRAM_CHAT_ID"))
    if not token or not chat:
        print(f"[dry-run {method}] {params}\n")
        return {}
    body = urllib.parse.urlencode({"chat_id": chat, "parse_mode": "HTML", **params}).encode()
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/{method}", data=body, timeout=30) as r:
        return json.loads(r.read()).get("result") or {}


def tg_send(text: str, **params) -> int | None:
    """Отправляет сообщение и возвращает его номер (нужен, чтобы потом дописать вердикт)."""
    try:
        return tg_call("sendMessage", text=text, disable_web_page_preview="false", **params).get("message_id")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        hint = {
            404: "токен неверный: проверьте секрет TELEGRAM_TOKEN (только токен вида 123:ABC..., без ссылки и пробелов)",
            401: "токен отозван или неверный: возьмите актуальный у @BotFather",
            400: "chat_id неверный или вы не нажали Start у бота: проверьте секрет TELEGRAM_CHAT_ID",
            403: "бот заблокирован в чате: разблокируйте его и нажмите Start",
        }.get(e.code, "")
        print(f"Telegram ошибка {e.code}: {hint}\nОтвет Telegram: {detail}", file=sys.stderr)
        raise SystemExit(1)


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def format_alert(al: dict) -> str:
    bh_line = f"Батарея: {al['battery']}%\n" if al.get("battery") else ""
    return (
        f"🔥 <b>{esc(al['model'])}</b>\n"
        f"{esc(al['title'])}\n\n"
        f"Цена: <b>{esc(al['price'])}</b> (~{al['price_eur']:.0f} €)\n"
        f"{bh_line}"
        f"Медиана рынка: {al['median_eur']} € · ниже на {al['discount_pct']}%\n"
        + (f"Продать примерно за {al['sell_eur']} € · прибыль ~{al['quick_profit_din']} дин\n"
           if al.get("quick_profit_din") is not None
           else f"Оценка бота: продать ~{al['sell_eur']} € · прибыль ~{al['profit_eur']} €\n")
        + (f"💬 Торгуйся до <b>{al['haggle_eur']} €</b>\n" if al.get("haggle_eur") else "")
        + f"Выборка: {al['sample']} объявл.\n{esc(al['url'])}"
    )


PENDING = "⏳ <b>Может быть выгодно. Claude проверяет, пока не покупай</b>\n\n"


# ---------- main ----------

def load_state() -> dict:
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    if "seen" not in state:  # старый формат: {название поиска: [id]}
        state = {"seen": {}, "prices": {}}
    return state


def save_alerts(new: list[dict]) -> None:
    """Дописывает находки в alerts.json. Файл публичный: только данные об объявлении."""
    if not new:
        return
    try:
        old = json.loads(ALERTS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        old = []
    ALERTS_FILE.write_text(json.dumps((old + new)[-ALERTS_KEEP:], ensure_ascii=False, indent=1) + "\n",
                           encoding="utf-8")


def save_verdict(ad_id: str, kind: str, reason: str, by: str) -> None:
    VERDICTS_DIR.mkdir(exist_ok=True)
    (VERDICTS_DIR / f"{ad_id}.json").write_text(json.dumps({
        "id": ad_id, "verdict": kind, "reason": reason, "by": by,
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def instant_check(ad: dict, al: dict, others: list[float], fam: dict) -> str | None:
    """Открывает само объявление и сразу отсекает явно невыгодное. Причина или None."""
    text, data, error = ad["description"], None, ""
    try:
        data = extract_next_data(http_get(ad["url"]))
        full = precheck.full_description(data, ad["id"])
        print(f"Описание {ad['id']}: {len(full)} знаков")
        text = full if len(full) > len(text) else text
    except Exception as e:  # не открылось — решаем по короткому описанию, остальное проверит Claude
        error = str(e)[:200]
        print(f"Объявление {ad['id']} не открылось: {e}", file=sys.stderr)
    time.sleep(config.REQUEST_PAUSE)
    try:
        save_page(ad, text, data, error, others)
    except Exception as e:  # снимок не важнее самой находки
        print(f"Снимок {ad['id']} не сохранён: {e}", file=sys.stderr)
    if fam.get("battery"):
        al["battery"] = al["battery"] or battery_health(f"{ad['title']} {text}")
    res = precheck.check(ad["title"], text, ad["price_eur"], others, al["battery"])
    al["quick_profit_din"], al["sell_eur"], al["haggle_eur"] = res["din"], res["sell"], res["haggle"]
    return res["skip"]


def save_page(ad: dict, text: str, data, error: str, others: list[float]) -> None:
    """Сохраняет то, что бот увидел на странице, чтобы Claude не открывал KP сам."""
    PAGES_DIR.mkdir(exist_ok=True)
    snap = precheck.page_snapshot(data, ad["id"]) if data else {}
    (PAGES_DIR / f"{ad['id']}.json").write_text(json.dumps({
        "id": ad["id"], "url": ad["url"], "title": ad["title"], "price": ad["price_text"],
        "fetched": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "opened": data is not None, "error": error,
        "description": precheck.hide_phones(text[:6000]), **snap,
        "market_prices_eur": sorted(round(p) for p in others),  # цены той же модели на KP из истории бота
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def prune_pages() -> None:
    """Держит снимки только для находок, которые ещё есть в alerts.json."""
    if not PAGES_DIR.exists():
        return
    try:
        keep = {str(a["id"]) for a in json.loads(ALERTS_FILE.read_text(encoding="utf-8"))}
    except (FileNotFoundError, ValueError):
        return
    for f in PAGES_DIR.glob("*.json"):
        if f.stem not in keep:
            f.unlink()


def update_status(total_found: int, blocked: str) -> None:
    """Пишет status.json и предупреждает один раз о поломке и один раз о восстановлении."""
    try:
        old = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        old = {}
    ok = total_found > 0 and not blocked
    fails = 0 if ok else old.get("fails_in_row", 0) + 1
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    STATUS_FILE.write_text(json.dumps({
        "last_run": now, "last_ok": now if ok else old.get("last_ok"), "ads_read": total_found,
        "blocked": blocked, "fails_in_row": fails,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if fails == FAILS_BEFORE_WARNING:
        why = f"KP отказывает боту ({blocked})" if blocked else "не удалось прочитать ни одного объявления"
        tg_send(f"⚠️ KP-бот: {why}, {fails} запуска подряд. Claude увидит это при ближайшей проверке.")
    elif ok and old.get("fails_in_row", 0) >= FAILS_BEFORE_WARNING:
        tg_send("✅ KP-бот снова работает.")


def fetch_family(fam: dict) -> list[dict]:
    ads, ids = [], set()
    for query, (cat, grp), pages in fam["queries"]:
        for page in range(1, pages + 1):
            try:
                page_ads = parse_ads(http_get(search_url(query, page, cat, grp)))
            except urllib.error.HTTPError as e:
                print(f"[{fam['name']}] '{query}' стр.{page}: ошибка {e}", file=sys.stderr)
                if e.code in (403, 429):
                    raise Blocked(f"HTTP {e.code}") from e
                break
            except Exception as e:  # сайт недоступен — идём дальше
                print(f"[{fam['name']}] '{query}' стр.{page}: ошибка {e}", file=sys.stderr)
                break
            time.sleep(config.REQUEST_PAUSE)
            new = [a for a in page_ads if a["id"] not in ids]
            ids.update(a["id"] for a in new)
            ads += new
            if len(page_ads) < 30:  # последняя страница
                break
    return ads


def main() -> int:
    if not os.environ.get("DRY_RUN") and not (os.environ.get("TELEGRAM_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID")):
        print("Нет секретов TELEGRAM_TOKEN / TELEGRAM_CHAT_ID. Добавьте их в "
              "Settings → Secrets and variables → Actions. Для локальной проверки: DRY_RUN=1.",
              file=sys.stderr)
        return 1

    state = load_state()
    seen_all, prices = state["seen"], state["prices"]
    total_found, new_families, alerts = 0, [], []

    blocked, for_claude = "", []
    for fam in config.FAMILIES:
        try:
            ads = fetch_family(fam)
        except Blocked as e:
            blocked = str(e)
            break
        total_found += len(ads)
        first_time = fam["name"] not in seen_all
        seen = set(seen_all.get(fam["name"], []))

        classified = [(a, classify(a, fam)) for a in ads]
        classified = [(a, k) for a, k in classified if k]
        # Пополняем историю цен по каждой модели
        for a, key in classified:
            hist = prices.setdefault(key, {})
            hist[a["id"]] = a["price_eur"]
            if len(hist) > config.HISTORY_PER_MODEL:
                for old in sorted(hist, key=int)[:-config.HISTORY_PER_MODEL]:
                    del hist[old]
        print(f"[{fam['name']}] объявлений: {len(ads)}, с понятной моделью: {len(classified)}")

        if first_time:
            new_families.append(fam["name"])
        else:
            for a, key in classified:
                if a["id"] in seen:
                    continue
                others = [p for i, p in prices[key].items() if i != a["id"]]
                if len(others) < config.MIN_SAMPLE:
                    continue
                median = robust_median(others)
                if median is None:
                    continue
                ev = evaluate(a, median, fam)
                if not ev:
                    continue
                al = {
                    "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "id": a["id"], "model": key, "title": a["title"], "url": a["url"],
                    "price": a["price_text"], "price_eur": a["price_eur"],
                    "median_eur": round(median), "discount_pct": round(ev["discount"]),
                    "sell_eur": round(ev["sell"]), "profit_eur": round(ev["profit"]),
                    "battery": ev["bh"], "sample": len(others),
                }
                reason = instant_check(a, al, others, fam)
                if reason:
                    al["msg_id"] = tg_send(f"❌ <b>НЕ БЕРИ</b>\n{esc(reason)}\n\n{format_alert(al)}",
                                           disable_notification="true")
                    save_verdict(al["id"], "skip", reason, "bot")
                else:
                    al["msg_id"] = tg_send(PENDING + format_alert(al))
                    for_claude.append(al["id"])
                alerts.append(al)
        seen_all[fam["name"]] = sorted(seen | {a["id"] for a in ads}, key=int)[-3000:]

    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")))
    save_alerts(alerts)
    prune_pages()
    print(f"Уведомлений: {len(alerts)}")
    NEW_IDS_FILE.write_text(" ".join(for_claude))
    update_status(total_found, blocked)
    if new_families:
        tg_send("✅ KP-бот: начал следить за " + esc(", ".join(new_families)) + ".\n"
                "Текущие объявления запомнил, буду присылать только новые ниже рынка.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
