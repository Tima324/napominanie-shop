#!/usr/bin/env python3
"""Бот-помощник: собирает товары из каналов оптовиков, оформляет пост
в стиле магазина и присылает владельцу на проверку. После нажатия
«Опубликовать» пост уходит в канал магазина (а оттуда — на сайт).

Запускается по расписанию в GitHub Actions (.github/workflows/bot.yml).
Каждый запуск: проверяет каналы поставщиков, отправляет новые черновики,
затем несколько минут отвечает на кнопки и сообщения.

Переменные окружения:
  BOT_TOKEN   — токен бота от @BotFather (секрет репозитория)
  STATE       — путь к файлу состояния (по умолчанию bot/state.json)
  RUN_SECONDS — сколько секунд слушать кнопки (по умолчанию 240)
  GH_TOKEN, GITHUB_REPOSITORY — чтобы после публикации сразу обновить сайт
"""
import html
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

# ---------- настройки ----------
SOURCES = [  # открытые каналы оптовиков
    "books_shop_amal",
    "Ramadansvetislama",
    "marinkinbooks",
    "sunduk_sokrovisha",
    "svet_islama_magazin",
]
CHANNEL = "@napominanie_shop"       # куда публиковать
OWNER_USERNAME = "timaev_e"          # кому слать черновики (без @)
SITE = "https://napominanie-shop.ru/"
FIRST_RUN_PER_SOURCE = 2             # сколько последних постов прислать при самом первом запуске
MARKUPS = [30, 50, 100]              # кнопки наценки, %

_raw = re.sub(r"\s+", "", os.environ.get("BOT_TOKEN", ""))
_m = re.search(r"\d{6,12}:[A-Za-z0-9_-]{35}", _raw)   # токен, даже если скопировали с лишним текстом/пробелами
TOKEN = _m.group(0) if _m else _raw
STATE_PATH = os.environ.get("STATE", os.path.join(os.path.dirname(__file__), "state.json"))
RUN_SECONDS = int(os.environ.get("RUN_SECONDS", "240"))
UA = "Mozilla/5.0 (compatible; napominanie-shop-bot)"


# ---------- Telegram API ----------
class TgError(Exception):
    pass


def api(method, files=None, **params):
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    params = {k: v for k, v in params.items() if v is not None}
    if files:
        body, ctype = multipart(params, files)
    else:
        body, ctype = json.dumps(params).encode(), "application/json"
    req = urllib.request.Request(url, data=body, headers={"Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=70) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        data = json.loads(e.read() or b"{}")
    if not data.get("ok"):
        desc = data.get("description", "")
        if "retry after" in desc.lower():
            time.sleep(int(data.get("parameters", {}).get("retry_after", 5)) + 1)
            return api(method, files=files, **params)
        raise TgError(f"{method}: {desc}")
    return data["result"]


def multipart(fields, files):
    b = uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        if not isinstance(v, str):
            v = json.dumps(v, ensure_ascii=False)
        out.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    for name, data in files.items():
        out.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"{name}.jpg\"\r\n"
                   f"Content-Type: image/jpeg\r\n\r\n".encode() + data + b"\r\n")
    out.append(f"--{b}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={b}"


def safe(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except Exception as e:  # noqa: BLE001
        print("  ! " + str(e)[:200], file=sys.stderr)
        return None


def fetch(url, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=40) as r:
        data = r.read()
    return data if binary else data.decode("utf-8", "replace")


# ---------- разбор постов поставщиков ----------
def parse_channel(name):
    page = fetch(f"https://t.me/s/{name}")
    posts = []
    for chunk in re.split(r'<div class="tgme_widget_message_wrap', page)[1:]:
        m = re.search(r'data-post="([^"/]+)/(\d+)"', chunk)
        if not m:
            continue
        txt = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', chunk, re.S)
        text = ""
        if txt:
            text = re.sub(r"<br\s*/?>", "\n", txt.group(1))
            text = html.unescape(re.sub(r"<[^>]+>", "", text)).strip()
        imgs = re.findall(r"tgme_widget_message_photo_wrap[^>]*background-image:url\('([^']+)'\)", chunk)
        posts.append({"id": int(m.group(2)), "chan": m.group(1), "text": text, "imgs": imgs[:10]})
    return posts


NUM = r"\d{1,3}(?:[ ., ]\d{3})+|\d+"
EMOJI = re.compile(r"[\U0001F000-\U0001FFFF☀-➿⬀-⯿️‍⃣]+")
PRICE_LINE = re.compile(r"₽|руб|\d\s*р\.?\s*$|цена|\bопт\w*\.?\s*:?\s*\d|\bроз(?:н\w*|\.)?\s*:?\s*\d|💰", re.I)
PRICE_BITS = re.compile(r"(?:💰|цена|опт\w*|роз(?:н\w*|\.)?)\s*:?\s*|(?:" + NUM + r")(?:\s*/\s*(?:" + NUM + r"))*\s*(?:₽|руб\w*|р\b\.?)?", re.I)
JUNK_LINE = re.compile(
    r"whats\s?app|ватсап|вотсап|телеграм|telegram|по всем вопросам|обращайтесь|пишите|для заказа|"
    r"оформля|оптом|минимал|wildberries|ozon|instagram|доставк|отправк|репост|подпис|акция|"
    r"sold out|наличии ограничен|скидк|^\s*(новинка|новинки|новое поступление|поступление|снова в наличии|"
    r"в наличии|у нас новинка)[\s!.,]*$", re.I)


def to_int(s):
    return int(re.sub(r"\D", "", s))


def find_prices(text):
    """(опт, розница) — по строкам с ценами. Меньшая считается оптовой."""
    opt = retail = None
    vals = []
    for line in text.split("\n"):
        if not PRICE_LINE.search(line):
            continue
        l = re.sub(r"\(.*?\)", "", line)              # (12шт-пачка)
        l = re.sub(r"\d+\s*(шт|гр|г|мл|см|мм|м|кг|л|стр)\b", "", l, flags=re.I)
        lo = re.search(r"опт\D{0,6}(" + NUM + ")", l, re.I)
        ro = re.search(r"роз\w*\D{0,6}(" + NUM + ")", l, re.I)
        if lo:
            opt = to_int(lo.group(1))
        if ro:
            retail = to_int(ro.group(1))
        for v in re.findall(NUM, l):
            v = to_int(v)
            if 20 <= v <= 300000:
                vals.append(v)
    if opt is None and retail is None and vals:
        if len(vals) >= 2:
            opt, retail = min(vals), max(vals)
        else:
            retail = vals[0]
    return opt, retail


def clean_text(text):
    """Название + характеристики без цен, контактов и рекламы поставщика."""
    out = []
    for line in text.split("\n"):
        l = line
        l = re.sub(r"https?://\S+|t\.me/\S+|www\.\S+|wa\.me/\S+", "", l)
        l = re.sub(r"@\w{3,}", "", l)
        l = re.sub(r"\+?\d[\d\s\-()]{9,}\d", "", l)        # телефоны
        if JUNK_LINE.search(EMOJI.sub("", l)):
            continue
        if PRICE_LINE.search(l):
            paren = " ".join(re.findall(r"\([^()]*[A-Za-zА-Яа-яЁё][^()]*\)", l))
            rest = EMOJI.sub("", PRICE_BITS.sub(" ", re.sub(r"\(.*?\)", "", l))).strip(" \t-–•:/,.")
            rest = (rest + " " + paren).strip()
            if len(re.sub(r"[^A-Za-zА-Яа-яЁё]", "", rest)) < 3:
                continue
            l = rest
        l = re.sub(r"\b\d{3,}-\d+(?:[-/]\d+)*\b", "", l)    # артикулы 6678-6-7
        l = re.sub(r"\b\d{3,}-\d+/\d{3,}-\d+\b", "", l)
        l = re.sub(r"\b\d{5,}\b", "", l)
        l = EMOJI.sub("", l)
        l = re.sub(r"[\s,.]+$", "", l).strip(" \t-–•:")
        l = re.sub(r"\s{2,}", " ", l)
        l = re.sub(r"^стр\.?\s*(\d+)$", r"Страниц: \1", l, flags=re.I)
        l = re.sub(r"^(\d+[,.]?\d*\s*[хx*×]\s*\d+[,.]?\d*(?:\s*[хx*×]\s*\d+[,.]?\d*)?\s*(?:см|мм|м)?)$",
                   lambda m: "Размер: " + re.sub(r"\s*[хx*×]\s*", " × ", m.group(1)), l, flags=re.I)
        l = re.sub(r"^(новинка|новое поступление|снова в наличии)[\s!.,:]+", "", l, flags=re.I)
        if len(re.sub(r"[^A-Za-zА-Яа-яЁё0-9]", "", l)) < 2:
            continue
        l = re.sub(r"^([А-Яа-яЁёA-Za-z ]{2,20}):\s*(\S)", r"\1: \2", l)
        if l.isupper() and len(l) > 3:
            l = l[0] + l[1:].lower()
        out.append(l)
    out = [l[0].upper() + l[1:] for l in out]
    body = "\n".join(out)
    return body[:850]


def round_price(v):
    step = 50 if v >= 1000 else 10
    return int(math.ceil(v / step) * step)


def fmt(v):
    return f"{v:,}".replace(",", " ") + " ₽"


def caption(d):
    t = d["text"].strip()
    return (t + "\n" if t else "") + (f"Цена: {fmt(d['price'])}" if d.get("price") else "")


# ---------- состояние ----------
def load_state():
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            st = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        st = {}
    st.setdefault("offset", 0)
    st.setdefault("owner", None)
    st.setdefault("seen", {})
    st.setdefault("drafts", {})
    st.setdefault("next", 1)
    st.setdefault("await", {})     # id подсказки -> [id черновика, "price"|"text"]
    st.setdefault("albums", {})    # пересланные альбомы, которые ещё собираются
    return st


def save_state(st):
    # старые закрытые черновики не храним вечно
    done = [k for k, d in st["drafts"].items() if d.get("status") != "new"]
    for k in sorted(done, key=int)[:-300]:
        del st["drafts"][k]
    os.makedirs(os.path.dirname(STATE_PATH) or ".", exist_ok=True)
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)


# ---------- черновики ----------
def keyboard(d):
    rows = []
    base = d.get("opt") or d.get("retail")
    pr = []
    if d.get("retail") and d.get("opt"):
        pr.append({"text": f"= рознице {fmt(d['retail'])}", "callback_data": f"p:{d['id']}:{d['retail']}"})
    if base:
        for m in MARKUPS:
            v = round_price(base * (1 + m / 100))
            pr.append({"text": f"+{m}% → {fmt(v)}", "callback_data": f"p:{d['id']}:{v}"})
    for i in range(0, len(pr), 2):
        rows.append(pr[i:i + 2])
    rows.append([{"text": "💰 Своя цена", "callback_data": f"ap:{d['id']}"},
                 {"text": "✏️ Изменить текст", "callback_data": f"at:{d['id']}"}])
    rows.append([{"text": "✅ Опубликовать", "callback_data": f"pub:{d['id']}"},
                 {"text": "❌ Пропустить", "callback_data": f"skip:{d['id']}"}])
    return {"inline_keyboard": rows}


def control_text(d):
    e = html.escape
    src = (f'из <a href="https://t.me/{d["src"]}">@{e(d["src"].split("/")[0])}</a>'
           if d.get("src") else "пересланный пост")
    info = []
    if d.get("opt"):
        info.append(f"опт {fmt(d['opt'])}")
    if d.get("retail"):
        info.append(f"розница у них {fmt(d['retail'])}")
    head = f"🆕 <b>Товар №{d['id']}</b> — {src}\n"
    if info:
        head += "У поставщика: " + ", ".join(info) + "\n"
    head += f"Ваша цена: <b>{fmt(d['price']) if d.get('price') else 'не указана — выберите ниже'}</b>\n"
    head += "\n<i>Так пост будет выглядеть в канале:</i>\n"
    body = f"<blockquote>{e(caption(d)) or '(пусто)'}</blockquote>"
    tail = ("\n\nЧтобы поменять цену или текст — нажмите кнопку или просто ответьте на это "
            "сообщение числом (цена) или новым текстом.")
    return head + body + tail


def send_draft(st, d):
    owner = st["owner"]
    msgs = None
    if d.get("photos"):
        media, files = [], {}
        for i, ph in enumerate(d["photos"][:10]):
            if ph.get("file_id"):
                media.append({"type": "photo", "media": ph["file_id"]})
            else:
                data = safe(fetch, ph["url"], True)
                if not data:
                    continue
                files[f"p{i}"] = data
                media.append({"type": "photo", "media": f"attach://p{i}"})
        if media:
            msgs = safe(api, "sendMediaGroup", files=files or None, chat_id=owner, media=media,
                        disable_notification=True)
    if msgs:
        d["photos"] = [{"file_id": m["photo"][-1]["file_id"]} for m in msgs if m.get("photo")]
    elif d.get("photos") and not any(p.get("file_id") for p in d["photos"]):
        d["photos"] = []
    reply = msgs[0]["message_id"] if msgs else None
    m = api("sendMessage", chat_id=owner, text=control_text(d), parse_mode="HTML",
            reply_markup=keyboard(d), disable_web_page_preview=True,
            reply_parameters={"message_id": reply, "allow_sending_without_reply": True} if reply else None)
    d["ctrl"] = m["message_id"]


def refresh(st, d, note=None):
    if d["status"] == "new":
        text, kb = control_text(d), keyboard(d)
    else:
        text, kb = note or "", None
    safe(api, "editMessageText", chat_id=st["owner"], message_id=d["ctrl"], text=text,
         parse_mode="HTML", disable_web_page_preview=True, reply_markup=kb)


def new_draft(st, text, photos, src=None):
    did = str(st["next"])
    st["next"] += 1
    opt, retail = find_prices(text)
    price = retail if retail else (round_price(opt * 1.3) if opt else None)
    d = {"id": did, "src": src, "text": clean_text(text), "opt": opt, "retail": retail,
         "price": price, "photos": photos, "status": "new", "t": int(time.time())}
    st["drafts"][did] = d
    send_draft(st, d)
    return d


def publish(st, d):
    cap = caption(d)
    if len(cap) > 1024:
        cap = cap[:1000].rsplit("\n", 1)[0] + "\n" + f"Цена: {fmt(d['price'])}"
    if d.get("photos"):
        media = [{"type": "photo", "media": p["file_id"]} for p in d["photos"][:10]]
        media[0]["caption"] = cap
        res = api("sendMediaGroup", chat_id=CHANNEL, media=media)
        mid = res[0]["message_id"]
    else:
        mid = api("sendMessage", chat_id=CHANNEL, text=cap)["message_id"]
    d["status"] = "published"
    d["post"] = mid
    ch = CHANNEL.lstrip("@")
    refresh(st, d, f"✅ <b>Опубликовано</b>: <a href=\"https://t.me/{ch}/{mid}\">пост в канале</a>\n"
                   f"<blockquote>{html.escape(cap)}</blockquote>\nНа сайте появится в течение нескольких минут.")
    st["publish_happened"] = True


# ---------- обработка сообщений ----------
HELP = ("Ассаляму алейкум! Я помогаю выкладывать товары в канал.\n\n"
        "• Сам слежу за каналами оптовиков и присылаю новые товары на проверку.\n"
        "• Перешлите мне пост из любого канала (даже закрытого) или пришлите фото с подписью — "
        "я оформлю его как пост для канала.\n"
        "• Под каждым товаром есть кнопки: цена, текст, «Опубликовать», «Пропустить».\n\n"
        "Команды: /list — товары, ждущие решения.")


def is_owner(st, user):
    if not user:
        return False
    if st["owner"] and user.get("id") == st["owner"]:
        return True
    if (user.get("username") or "").lower() == OWNER_USERNAME.lower():
        st["owner"] = user["id"]
        return True
    return False


def draft_by_ctrl(st, mid):
    for d in st["drafts"].values():
        if d.get("ctrl") == mid and d["status"] == "new":
            return d
    return None


def handle_callback(st, cq):
    if not is_owner(st, cq.get("from")):
        safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Нет доступа")
        return
    parts = (cq.get("data") or "").split(":")
    d = st["drafts"].get(parts[1]) if len(parts) > 1 else None
    if not d or d["status"] != "new":
        safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Этот товар уже обработан")
        return
    act = parts[0]
    note = None
    if act == "p":
        d["price"] = int(parts[2])
        refresh(st, d)
        note = f"Цена: {fmt(d['price'])}"
    elif act in ("ap", "at"):
        kind = "price" if act == "ap" else "text"
        q = ("Напишите цену числом, например 1450" if kind == "price" else
             "Пришлите новый текст поста (без цены — её я добавлю сам)")
        m = api("sendMessage", chat_id=st["owner"], text=f"Товар №{d['id']}: {q}",
                reply_markup={"force_reply": True, "input_field_placeholder": "1450" if kind == "price" else "Текст"},
                reply_parameters={"message_id": d["ctrl"], "allow_sending_without_reply": True})
        st["await"][str(m["message_id"])] = [d["id"], kind]
    elif act == "pub":
        if not d.get("price"):
            note = "Сначала укажите цену"
        else:
            try:
                publish(st, d)
                note = "Опубликовано ✅"
            except TgError as e:
                note = "Не получилось опубликовать"
                safe(api, "sendMessage", chat_id=st["owner"],
                     text=f"Не удалось опубликовать товар №{d['id']}: {e}\n\n"
                          f"Проверьте, что бот добавлен администратором канала {CHANNEL} "
                          f"с правом публиковать сообщения.")
    elif act == "skip":
        d["status"] = "skipped"
        refresh(st, d, f"❌ Товар №{d['id']} пропущен")
        note = "Пропущено"
    safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text=note)


def handle_message(st, msg):
    user = msg.get("from")
    if msg.get("chat", {}).get("type") != "private":
        return
    if not is_owner(st, user):
        safe(api, "sendMessage", chat_id=msg["chat"]["id"],
             text=f"Это служебный бот магазина Napominanie Shop.\nКаталог товаров: {SITE}")
        return
    text = msg.get("text") or msg.get("caption") or ""
    reply = msg.get("reply_to_message")

    # ответ на подсказку или на карточку товара
    if reply and not msg.get("photo"):
        target = st["await"].pop(str(reply["message_id"]), None)
        d = None
        kind = None
        if target:
            d, kind = st["drafts"].get(target[0]), target[1]
        else:
            d = draft_by_ctrl(st, reply["message_id"])
        if d and d["status"] == "new":
            digits = re.sub(r"[\s₽рруб.]", "", text, flags=re.I)
            if kind != "text" and digits.isdigit():
                d["price"] = int(digits)
            elif kind == "price":
                safe(api, "sendMessage", chat_id=st["owner"], text="Нужно число, например 1450")
                return
            else:
                d["text"] = re.sub(r"\n?\s*цена\s*:?.*$", "", text.strip(), flags=re.I | re.S).strip()
            refresh(st, d)
            safe(api, "sendMessage", chat_id=st["owner"], text=f"Готово, товар №{d['id']} обновлён 👆",
                 disable_notification=True)
            return

    if msg.get("photo"):
        photo = {"file_id": msg["photo"][-1]["file_id"]}
        gid = msg.get("media_group_id")
        if gid:
            a = st["albums"].setdefault(gid, {"photos": [], "text": "", "src": None, "t": 0})
            a["photos"].append(photo)
            a["text"] = a["text"] or text
            a["src"] = a["src"] or fwd_src(msg)
            a["t"] = time.time()
        else:
            new_draft(st, text, [photo], fwd_src(msg))
        return

    if text.startswith("/list"):
        waiting = [d for d in st["drafts"].values() if d["status"] == "new"]
        if not waiting:
            safe(api, "sendMessage", chat_id=st["owner"], text="Все товары обработаны 👍")
        for d in waiting[:15]:
            safe(api, "sendMessage", chat_id=st["owner"], text=f"Товар №{d['id']} ждёт решения 👆",
                 reply_parameters={"message_id": d["ctrl"], "allow_sending_without_reply": True})
        return
    if msg.get("forward_origin") and text:
        new_draft(st, text, [], fwd_src(msg))
        return
    safe(api, "sendMessage", chat_id=st["owner"], text=HELP)


def fwd_src(msg):
    o = msg.get("forward_origin") or {}
    ch = o.get("chat") or {}
    if ch.get("username") and o.get("message_id"):
        return f"{ch['username']}/{o['message_id']}"
    return None


def flush_albums(st, force=False):
    for gid, a in list(st["albums"].items()):
        if force or time.time() - a["t"] > 3:
            del st["albums"][gid]
            new_draft(st, a["text"], a["photos"], a["src"])


def poll(st, seconds):
    end = time.time() + seconds
    while time.time() < end:
        timeout = 3 if st["albums"] else int(max(1, min(25, end - time.time())))
        ups = safe(api, "getUpdates", offset=st["offset"], timeout=timeout,
                   allowed_updates=["message", "callback_query"]) or []
        for u in ups:
            st["offset"] = u["update_id"] + 1
            try:
                if "callback_query" in u:
                    handle_callback(st, u["callback_query"])
                elif "message" in u:
                    handle_message(st, u["message"])
            except Exception as e:  # noqa: BLE001
                print("  ! update:", e, file=sys.stderr)
        flush_albums(st)
        save_state(st)
    flush_albums(st, force=True)


# ---------- каналы поставщиков ----------
def check_sources(st):
    if not st["owner"]:
        return
    for name in SOURCES:
        try:
            posts = parse_channel(name)
        except Exception as e:  # noqa: BLE001
            print(f"  ! {name}: {e}", file=sys.stderr)
            continue
        key = name.lower()
        last = st["seen"].get(key)
        cand = [p for p in posts if p["imgs"] and any(find_prices(p["text"]))]
        if last is None:
            new = cand[-FIRST_RUN_PER_SOURCE:]
        else:
            new = [p for p in cand if p["id"] > last]
        if posts:
            st["seen"][key] = max([p["id"] for p in posts] + [last or 0])
        for p in new[-10:]:
            safe(new_draft, st, p["text"], [{"url": u} for u in p["imgs"]], f"{p['chan']}/{p['id']}")
            save_state(st)
        print(f"  {name}: новых товаров {len(new)}")


def trigger_site_update():
    tok, repo = os.environ.get("GH_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not tok or not repo:
        return
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/actions/workflows/update-catalog.yml/dispatches",
        data=json.dumps({"ref": "main"}).encode(), method="POST",
        headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"})
    safe(urllib.request.urlopen, req, timeout=30)


def main():
    if not TOKEN:
        print("BOT_TOKEN не задан — бот пропускает запуск. Добавьте секрет BOT_TOKEN в настройках репозитория.")
        return
    st = load_state()
    st.pop("publish_happened", None)
    me = api("getMe")
    print(f"Бот @{me['username']}")
    poll(st, 1)                 # сначала разобрать накопившиеся нажатия
    check_sources(st)
    save_state(st)
    if not st["owner"]:
        print(f"Владелец ещё не написал боту. Откройте t.me/{me['username']} и нажмите «Старт».")
    if st["owner"]:
        poll(st, RUN_SECONDS)
    else:
        # ждём, пока владелец нажмёт «Старт», и сразу присылаем товары
        end = time.time() + RUN_SECONDS
        while time.time() < end and not st["owner"]:
            poll(st, 20)
        if st["owner"]:
            check_sources(st)
            poll(st, max(0, end - time.time()))
    if st.pop("publish_happened", False):
        trigger_site_update()
    save_state(st)


if __name__ == "__main__":
    main()
