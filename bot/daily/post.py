#!/usr/bin/env python3
"""Ежедневное напоминание: картинка + короткое пояснение (тафсир или история).

Каждый день берётся следующая карточка из cards.json (по кругу).
Запускается из .github/workflows/daily-card.yml.

Переменные окружения:
  BOT_TOKEN  — токен бота (тот же секрет, что у основного бота)
  TARGET     — "owner" (прислать только владельцу на проверку) или "channel"
  CARD_INDEX — номер карточки (необязательно, для проверки); по умолчанию — по дате
"""
import datetime
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from card import render  # noqa: E402

CHANNEL = "@napominanie444"
START = datetime.date(2026, 12, 22)   # с этого дня — карточка №1
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "..", "state.json")

_raw = re.sub(r"\s+", "", os.environ.get("BOT_TOKEN", ""))
_m = re.search(r"\d{6,12}:[A-Za-z0-9_-]{35}", _raw)
TOKEN = _m.group(0) if _m else _raw


def send_photo(chat_id, photo, caption, kb=None):
    b = uuid.uuid4().hex
    parts = []
    fields = [("chat_id", str(chat_id)), ("caption", caption), ("parse_mode", "HTML")]
    if kb:
        fields.append(("reply_markup", json.dumps(kb, ensure_ascii=False)))
    for k, v in fields:
        parts.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    parts.append(f"--{b}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"card.jpg\"\r\n"
                 f"Content-Type: image/jpeg\r\n\r\n".encode() + photo + b"\r\n")
    parts.append(f"--{b}--\r\n".encode())
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendPhoto", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        data = json.loads(e.read() or b"{}")
    if not data.get("ok"):
        sys.exit("Telegram: " + data.get("description", "ошибка"))


def caption(c):
    e = html.escape
    text = f"<b>{e(c['head'])}</b>\n\n{e(c['note'])}"
    if c.get("ref"):
        text += f"\n\n<i>📚 {e(c['ref'])}</i>"
    text += '\n\n<a href="https://t.me/napominanie444">تذكير | Напоминание</a>'
    return text


def main():
    cards = json.load(open(os.path.join(HERE, "cards.json"), encoding="utf-8"))
    idx = os.environ.get("CARD_INDEX", "").strip()
    if idx:
        i = (int(idx) - 1) % len(cards)
    else:
        today = (datetime.datetime.utcnow() + datetime.timedelta(hours=3)).date()   # Москва
        i = (today - START).days % len(cards)
    c = cards[i]
    target = os.environ.get("TARGET", "owner")
    if target == "channel":
        chat = CHANNEL
    else:
        try:
            chat = json.load(open(STATE, encoding="utf-8")).get("owner")
        except (OSError, ValueError):
            chat = None
        if not chat:
            sys.exit("Не знаю ваш чат: напишите боту /start и запустите ещё раз.")
    # владельцу — с кнопками: бот (bot.py) по нажатию копирует это сообщение в канал
    kb = None if target == "channel" else {"inline_keyboard": [[
        {"text": "🚀 Опубликовать в канал", "callback_data": "dc:pub"},
        {"text": "❌ Не надо", "callback_data": "dc:no"}]]}
    send_photo(chat, render(c, seed=i * 5 + 5), caption(c), kb)
    print(f"Отправлена карточка №{i + 1} «{c['head']}» → {target}")


if __name__ == "__main__":
    main()
