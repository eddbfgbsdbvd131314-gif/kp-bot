"""Ставит вердикт Claude на сообщение бота в Telegram.

Запускается из verdict.yml. VERDICTS — JSON-список:
[{"id": "198...", "verdict": "buy|maybe|skip", "reason": "...", "seller_msg": "..."}]
"""
import json
import os
import sys
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

from monitor import ALERTS_FILE, esc, format_alert, tg_call, tg_send

DIR = Path(__file__).with_name("verdicts")
HEAD = {"buy": "✅ <b>БРАТЬ</b>", "maybe": "🟡 <b>БРАТЬ, ЕСЛИ…</b>", "skip": "❌ <b>НЕ БЕРИ</b>"}


def apply(v: dict, alerts: dict) -> None:
    ad_id, kind = str(v["id"]), v["verdict"]
    if kind not in HEAD or ad_id not in alerts:
        raise ValueError(f"неизвестный вердикт или объявление: {ad_id} {kind}")
    al = alerts[ad_id]
    head = f"{HEAD[kind]}\n{esc(str(v.get('reason', ''))[:1200])}"
    text = f"{head}\n\n{format_alert(al)}"
    edited = False
    if al.get("msg_id"):
        try:
            tg_call("editMessageText", message_id=al["msg_id"], text=text, disable_web_page_preview="true")
            edited = True
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            edited = "not modified" in detail
            print(f"Не удалось изменить сообщение {ad_id}: {e.code} {detail}", file=sys.stderr)
    if not edited:
        tg_send(text)
    if kind != "skip":  # правка сообщения приходит без звука, поэтому хорошее пишем ещё и ответом
        msg = str(v.get("seller_msg", ""))[:900]
        note = f"{HEAD[kind]}: {esc(al['title'])}, {esc(al['price'])}"
        if msg:
            note += f"\n\nСообщение продавцу (нажми, чтобы скопировать):\n<code>{esc(msg)}</code>"
        extra = {"reply_to_message_id": al["msg_id"], "allow_sending_without_reply": "true"} if al.get("msg_id") else {}
        tg_send(note, **extra)
    DIR.mkdir(exist_ok=True)
    (DIR / f"{ad_id}.json").write_text(json.dumps({
        "id": ad_id, "verdict": kind, "reason": v.get("reason", ""),
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> int:
    alerts = {a["id"]: a for a in json.loads(ALERTS_FILE.read_text(encoding="utf-8"))}
    bad = 0
    for v in json.loads(os.environ["VERDICTS"]):
        try:
            apply(v, alerts)
        except (KeyError, ValueError, TypeError) as e:
            bad += 1
            print(f"Пропущен вердикт: {e}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
