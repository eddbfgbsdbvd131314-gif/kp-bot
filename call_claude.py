"""Сразу после находки запускает проверку Claude (нужен секрет CLAUDE_FIRE_TOKEN).
В секрет вставляются вместе Fire URL и токен задачи, в любом порядке.

Передаёт только номера объявлений. Если секрета нет или запуск не удался,
находки подберёт плановая проверка, поэтому ошибка здесь не роняет бота.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

from monitor import NEW_IDS_FILE

URL = "https://api.anthropic.com/v1/claude_code/routines/{}/fire"


def main() -> None:
    ids = NEW_IDS_FILE.read_text().split() if NEW_IDS_FILE.exists() else []
    if not ids:
        return
    secret = os.environ.get("CLAUDE_FIRE_TOKEN", "")
    m, task = re.search(r"sk-ant-[A-Za-z0-9_-]+", secret), re.search(r"trig_[A-Za-z0-9]+", secret)
    if not m or not task:
        print("CLAUDE_FIRE_TOKEN не задан или в нём нет ссылки либо токена: находки проверит плановая проверка.")
        return
    req = urllib.request.Request(URL.format(task.group(0)), data=json.dumps({"text": "new_ids: " + " ".join(ids)}).encode(), headers={
        "Authorization": f"Bearer {m.group(0)}", "anthropic-version": "2023-06-01",
        "anthropic-beta": "experimental-cc-routine-2026-04-01", "Content-Type": "application/json"})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                print("Claude запущен:", r.status, "объявлений:", len(ids))
            return
        except urllib.error.HTTPError as e:
            print(f"Claude не запустился: HTTP {e.code}", file=sys.stderr)
            if e.code != 503 or attempt:  # повторяем только перегрузку, иначе будут двойные проверки
                return
            time.sleep(20)
        except OSError as e:
            print(f"Claude не запустился: {e}", file=sys.stderr)
            return


if __name__ == "__main__":
    main()
