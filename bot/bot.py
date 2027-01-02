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
  FIREBASE_SECRET — секрет базы Firebase: отзывы с сайта (проверка и публикация)
  VK_TOKEN    — ключ доступа сообщества VK (необязательно): товар публикуется и в группу VK
"""
from textfix import tidy_name, fix_spelling, sentence_case
import difflib
import html
import io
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
    "ramadan_mubarak_sunduk",
    "svet_islama_magazin",
]
CHANNEL = "@napominanie_shop"       # куда публиковать
OWNER_USERNAME = "timaev_e"          # кому слать черновики (без @)
SITE = "https://napominanie-shop.ru/"
FIRST_RUN_PER_SOURCE = 2             # сколько последних постов прислать при самом первом запуске
MARKUPS = [30, 50, 100]              # кнопки наценки, %

# Как бот считает рекомендуемую цену.
# Закупка = розница поставщика (столько вы платите за 1 шт.), если её нет — оптовая цена.
# Наценка покрывает дорогу, отправку и ваш труд: дешёвым товарам больше, дорогим меньше.
TIERS = [            # (закупка до, наценка)
    (200, 1.00),     # до 200 ₽ — ×2
    (500, 0.70),     # до 500 ₽ — +70%
    (1500, 0.50),    # до 1500 ₽ — +50%
    (3000, 0.40),    # до 3000 ₽ — +40%   (ихрам 1600 → 2250)
    (10**9, 0.30),   # дороже — +30%
]
MIN_PROFIT = 50      # не меньше стольких рублей прибыли с товара
# Ежедневная подборка: товары поставщиков за последний месяц, которых нет в канале
DIGEST_PER_DAY = 5   # сколько товаров присылать в подборке
DIGEST_HOUR = 10     # во сколько (по Москве)
DIGEST_DAYS = 30     # за сколько последних дней смотреть
RAMADAN = ["2027-02-08", "2028-01-28", "2029-01-16", "2030-01-05", "2030-12-26"]  # перед Рамаданом — товары к нему выше
DUP_DISTANCE = 6     # насколько похожими должны быть фото, чтобы считать товар повтором (0–64)

_raw = re.sub(r"\s+", "", os.environ.get("BOT_TOKEN", ""))
_m = re.search(r"\d{6,12}:[A-Za-z0-9_-]{35}", _raw)   # токен, даже если скопировали с лишним текстом/пробелами
TOKEN = _m.group(0) if _m else _raw
STATE_PATH = os.environ.get("STATE", os.path.join(os.path.dirname(__file__), "state.json"))
RUN_SECONDS = int(os.environ.get("RUN_SECONDS", "240"))
FB_SECRET = re.sub(r"\s+", "", os.environ.get("FIREBASE_SECRET", ""))
VK_TOKEN = re.sub(r"\s+", "", os.environ.get("VK_TOKEN", ""))
VK_V = "5.199"
VK_POST = False      # публиковать товары на стену VK (выключено по просьбе владельца)
UA = "Mozilla/5.0 (compatible; napominanie-shop-bot)"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG_CACHE = {}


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
        ext, ct = ("mp4", "video/mp4") if data[4:8] == b"ftyp" else ("jpg", "image/jpeg")
        out.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"{name}.{ext}\"\r\n"
                   f"Content-Type: {ct}\r\n\r\n".encode() + data + b"\r\n")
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
def parse_channel(name, before=None):
    page = fetch(f"https://t.me/s/{name}" + (f"?before={before}" if before else ""))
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
        dt = re.search(r'<time[^>]*datetime="([^"]+)"', chunk)
        posts.append({"id": int(m.group(2)), "chan": m.group(1), "text": text, "imgs": imgs[:10],
                      "date": dt.group(1)[:10] if dt else ""})
    return posts


NUM = r"\d{1,3}(?:[ ., ]\d{3})+|\d+"
EMOJI = re.compile(r"[\U0001F000-\U0001FFFF☀-➿⬀-⯿️‍⃣]+")
PRICE_LINE = re.compile(r"₽|руб|\d\s*р\.?\s*$|цена|\bопт\w*\.?\s*:?\s*\d|\bроз(?:н\w*|\.)?\s*:?\s*\d|💰", re.I)
PRICE_BITS = re.compile(r"(?:💰|цена|опт\w*|роз(?:н\w*|\.)?)\s*:?\s*|(?:" + NUM + r")(?:\s*/\s*(?:" + NUM + r"))*\s*(?:₽|руб\w*|р\b\.?)?", re.I)
JUNK_LINE = re.compile(
    r"whats\s?app|ватсап|вотсап|телеграм|telegram|по всем вопросам|обращайтесь|пишите|для заказа|"
    r"оформля|оптом|минимал|wildberries|ozon|instagram|доставк|отправк|репост|подпис|акция|"
    r"sold out|дилер|в большом количестве|не упустите|дорогие клиенты|наличии ограничен|скидк|^\s*(новинка|новинки|новое поступление|поступление|снова в наличии|"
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
        l = sentence_case(l)          # КАПС → обычный регистр, имена и «Названия» с заглавной
        out.append(l)
    out = [l[0].upper() + l[1:] for l in out]
    body = "\n".join(out)
    return body[:850]


def find_items(text):
    """Несколько товаров в одном посте: «Название 1650/1850₽». Название может идти в несколько строк
    («ПОЧЕМУ НАС / ПОСТИГАЮТ ИСПЫТАНИЯ! 450₽»), цена — отдельной строкой. Возвращает [] если товар один."""
    items, buf = [], []
    for line in text.split("\n"):
        if not line.strip():
            buf = []
            continue
        if not PRICE_LINE.search(line):
            buf.append(line)
            continue
        m = re.search(r"(?:💰|цена\s*:?)?\s*(?:" + NUM + r")(?:\s*/\s*(?:" + NUM + r"))*\s*(?:₽|руб\w*|р\b\.?)", line, re.I)
        head = line[:m.start()] if m and m.start() > 0 else ("" if m else clean_text(line))
        name = " ".join(EMOJI.sub("", x).strip(" \t-–—•:|,.") for x in buf[-4:] + [head])
        name = tidy_name(name)
        o, r = find_prices(m.group(0) if m else line)
        if (len(re.sub(r"[^A-Za-zА-Яа-яЁё]", "", name)) < 3 or not (o or r)
                or re.fullmatch(r"(?i)(акционная|старая|новая|наша|оптовая|розничная)?\s*(цена|опт|розница|скидка)\w*", name)):
            buf = []
            continue
        items.append({"n": name, "opt": o or r, "retail": r or o, "line": line, "lines": buf[-4:]})
        buf = []
    return items if len(items) >= 2 else []


def item_price(it, markup=None):
    c = it.get("retail") or it.get("opt")
    if markup is not None:
        return round_price(c * (1 + markup / 100))
    v, _ = suggest_for({"opt": it.get("opt"), "retail": it.get("retail")})
    return v


def round_price(v):
    step = 10 if v < 1000 else (50 if v < 5000 else 100)
    return int(math.ceil(v / step) * step)


def cost_of(d):
    """Сколько вы платите поставщику за 1 шт."""
    return d.get("cost") or d.get("retail") or d.get("opt")


def suggest_for(d):
    """Рекомендуемая цена и пояснение."""
    c = cost_of(d)
    if not c:
        return None, ""
    mk = next(m for lim, m in TIERS if c <= lim)
    v = round_price(max(c * (1 + mk), c + MIN_PROFIT))
    if d.get("cost"):
        src = "ваша закупка"
    elif d.get("retail"):
        src = "розница поставщика"
    else:
        src = "оптовая цена"
    return v, f"{src} {fmt(c)} + {round(mk * 100)}% (дорога, отправка, ваш труд)"


def profit_line(d):
    c = cost_of(d)
    if not (c and d.get("price")):
        return ""
    p = d["price"] - c
    pct = round(p * 100 / c)
    if p <= 0:
        out = f"⚠️ <b>Убыток {fmt(-p)}</b> — цена не выше закупки ({fmt(c)})!\n"
    else:
        warn = " ⚠️ маловато" if p < 30 or pct < 12 else ""
        out = f"Прибыль: <b>{fmt(p)}</b> (+{pct}%) при закупке по {fmt(c)}{warn}\n"
    if d.get("opt") and d["opt"] < c:
        out += f"Если брать оптом (по {fmt(d['opt'])}): прибыль {fmt(d['price'] - d['opt'])} с шт.\n"
    return out


# ---------- поиск повторов ----------
def dhash(data):
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data)).convert("L").resize((9, 8))
    except Exception:  # noqa: BLE001
        return None
    px = list(im.getdata())
    h = 0
    for r in range(8):
        for c in range(8):
            h = (h << 1) | (px[r * 9 + c] > px[r * 9 + c + 1])
    return h


def norm_title(t):
    t = re.sub(r"[^a-zа-яё0-9 ]", " ", (t or "").lower().replace("ё", "е"))
    return " ".join(w for w in t.split() if len(w) > 1)


_CATALOG = None


def catalog():
    """Товары, уже опубликованные в канале (из products.js сайта) + хэши их фото."""
    global _CATALOG
    if _CATALOG is not None:
        return _CATALOG
    _CATALOG = []
    try:
        src = open(os.path.join(ROOT, "products.js"), encoding="utf-8").read()
        prods = json.loads(re.search(r"window\.PRODUCTS\s*=\s*(\[.*\]);", src, re.S).group(1))
    except Exception as e:  # noqa: BLE001
        print("  ! каталог:", e, file=sys.stderr)
        return _CATALOG
    for p in prods:
        hs = []
        for rel in p.get("i", [])[:2]:
            try:
                with open(os.path.join(ROOT, rel), "rb") as f:
                    h = dhash(f.read())
                if h is not None:
                    hs.append(h)
            except OSError:
                pass
        _CATALOG.append({"title": p["t"], "n": norm_title(p["t"]), "price": p.get("p"), "id": p["id"], "h": hs,
                         "d": p.get("d") or ""})
    return _CATALOG


def hd(a, b):
    return bin(a ^ b).count("1")


def find_dup(st, hashes, title, skip_id=None):
    """(причина, название, ссылка) если товар уже был; иначе None."""
    ch = CHANNEL.lstrip("@")
    for h in hashes:
        for p in catalog():
            if any(hd(h, x) <= DUP_DISTANCE for x in p["h"]):
                return "уже есть в канале", p["title"], f"https://t.me/{ch}/{p['id']}"
        for d in st["drafts"].values():
            if d["id"] == skip_id or not d.get("h"):
                continue
            if any(hd(h, x) <= DUP_DISTANCE for x in d["h"]):
                reason = {"published": "уже опубликован", "skipped": "вы его уже пропускали",
                          "new": "уже ждёт решения"}[d["status"]]
                link = f"https://t.me/{ch}/{d['post']}" if d.get("post") else None
                return reason, first_line(d["text"]), link
    return None


def similar_titles(title, limit=2):
    n = norm_title(title)
    if len(n) < 4:
        return []
    out = []
    for p in catalog():
        r = difflib.SequenceMatcher(None, n, p["n"]).ratio()
        if r >= 0.72:
            out.append((r, p))
    out.sort(key=lambda x: -x[0])
    return [p for _, p in out[:limit]]


def first_line(t):
    return (t or "").strip().split("\n")[0][:60]


def fmt(v):
    return f"{v:,}".replace(",", " ") + " ₽"


def caption_html(d):
    """Как в канале магазина: название жирным, подписи «Длина:», «Цена:» жирным."""
    lines = caption(d).split("\n")
    out = []
    for i, l in enumerate(lines):
        mi = re.match(r"^(.{3,120}?):\s*(\d[\d\s]*₽)$", l) if d.get("items") else None
        if mi:
            out.append(f"<b>{html.escape(mi.group(1))}:</b> {html.escape(mi.group(2))}")
            continue
        m = re.match(r"^([А-Яа-яЁёA-Za-z0-9][А-Яа-яЁёA-Za-z0-9 .()-]{0,30}):\s*(.*)$", l)
        if m:
            out.append(f"<b>{html.escape(m.group(1))}:</b> {html.escape(m.group(2))}")
        elif i == 0:
            out.append(f"<b>{html.escape(l)}</b>")
        else:
            out.append(html.escape(l))
    return "\n".join(out)


def caption(d):
    t = d["text"].strip()
    if d.get("items"):
        lines = [f"{it['n']}: {fmt(it['price'])}" for it in d["items"]]
        return ltr((t + "\n\n" if t else "") + "\n".join(lines))
    sep = "\n\n" if d.get("ai") and "\n" in t else "\n"
    return ltr((t + sep if t else "") + (f"Цена: {fmt(d['price'])}" if d.get("price") else ""))


def ltr(s):
    """После арабских знаков (ﷺ, «Аллах» вязью) ставим невидимую метку письма слева направо,
    иначе Telegram переворачивает соседние «: 830 ₽»."""
    return re.sub(r"([\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]+)(?!\u200e)", "\\1\u200e", s)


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
    st.setdefault("done_src", [])  # посты поставщиков, которые уже присылали или отсеяли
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
    if d.get("kind") == "review":
        return {"inline_keyboard": [
            [{"text": "✏️ Изменить подпись", "callback_data": f"at:{d['id']}"}],
            [{"text": "✅ Опубликовать отзыв", "callback_data": f"pub:{d['id']}"},
             {"text": "❌ Пропустить", "callback_data": f"skip:{d['id']}"}]]}
    if d.get("items"):
        i = d["id"]
        return {"inline_keyboard": [
            [{"text": "💡 По формуле", "callback_data": f"pm:{i}:f"}] +
            [{"text": f"+{m}% ко всем", "callback_data": f"pm:{i}:{m}"} for m in MARKUPS[:2]],
            [{"text": "💰 Свои цены", "callback_data": f"ap:{i}"},
             {"text": "✏️ Изменить текст", "callback_data": f"at:{i}"}],
            [{"text": "✅ Опубликовать", "callback_data": f"pub:{i}"},
             {"text": "❌ Пропустить", "callback_data": f"skip:{i}"}]]}
    rows = []
    base = cost_of(d)
    pr = []
    if d.get("sug"):
        pr.append({"text": f"💡 {fmt(d['sug'])}", "callback_data": f"p:{d['id']}:{d['sug']}"})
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
    if d.get("kind") == "review":
        return (f"⭐ <b>Отзыв №{d['id']}</b>" + (f" ({e(d['note'])})" if d.get("note") else "") + "\n"
                "Проверьте, что на фото <b>не видно имени, номера и аватарки</b> клиента.\n\n"
                f"<i>Подпись в канале:</i>\n<blockquote>{e(d['text'])}</blockquote>\n\n"
                "Чтобы поменять подпись — нажмите «Изменить подпись» или ответьте на это сообщение текстом.\n"
                "На сайте отзыв появится сам в разделе «Отзывы».")
    src = (f'из <a href="https://t.me/{d["src"]}">@{e(d["src"].split("/")[0])}</a>'
           if d.get("src") else "пересланный пост")
    info = []
    if d.get("retail"):
        info.append(f"розница {fmt(d['retail'])}")
    if d.get("opt"):
        info.append(f"опт {fmt(d['opt'])} (если брать много)")
    if d.get("cost"):
        info.append(f"вы берёте за {fmt(d['cost'])}")
    wm = f"🧽 С фото убран логотип поставщика ({d['wm']} шт.)\n" if d.get("wm") else ""
    if d.get("ai"):
        wm += "🤖 Текст оформил ИИ" + (": " + e("; ".join(d["ai_fixes"])) if d.get("ai_fixes") else "") + "\n"
    if d.get("ai_warn"):
        wm += f"⚠️ <b>ИИ: фото и текст не совпадают?</b> {e(d['ai_warn'])}\n"
    head = f"🆕 <b>Товар №{d['id']}</b> — {src}\n" + wm
    if d.get("items"):
        head = f"🆕 <b>Товар №{d['id']}</b> — {src}\n{wm}<b>В посте {len(d['items'])} товаров</b>, цена на каждый:\n"
        for n, it in enumerate(d["items"], 1):
            c = it.get("retail") or it.get("opt")
            head += (f"{n}. {e(it['n'])}: <b>{fmt(it['price'])}</b> "
                     f"<i>(у поставщика {fmt(it['opt'])}/{fmt(it['retail'])}, +{fmt(it['price'] - c)})</i>\n")
        head += ("\n<i>Свои цены: нажмите «💰 Свои цены» или ответьте на это сообщение ценами по порядку, "
                 "через пробел или с новой строки.</i>\n")
        for p in d.get("sim", []):
            head += f"🔎 У вас похожий: «{e(p['title'])}»\n"
        if d.get("dup"):
            head += f"⚠️ <b>Возможно, повтор</b>: {e(d['dup'])}\n"
        return (head + "\n<i>Так пост будет выглядеть в канале:</i>\n"
                f"<blockquote>{e(caption(d))}</blockquote>")
    if info:
        head += "У поставщика: " + ", ".join(info) + "\n"
    head += f"Ваша цена: <b>{fmt(d['price']) if d.get('price') else 'не указана — выберите ниже'}</b>\n"
    head += profit_line(d)
    if d.get("why"):
        head += f"💡 Предложил {fmt(d['sug'])}: {e(d['why'])}\n"
    head += "<i>Берёте дешевле или дороже? Ответьте «закупка 1300» — пересчитаю.</i>\n"
    for p in d.get("sim", []):
        head += f"🔎 У вас похожий: «{e(p['title'])}»" + (f" — {fmt(p['price'])}" if p.get('price') else '') + "\n"
    if d.get("dup"):
        head += f"⚠️ <b>Возможно, повтор</b>: {e(d['dup'])}\n"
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
        w0 = WM_COUNT[0]
        for i, ph in enumerate(d["photos"][:10]):
            data = None
            if ph.get("file_id"):
                if d.get("src") and d.get("wm_checked") != WM_VER:   # фото поставщика — проверим на логотип
                    raw = tg_file(ph["file_id"])
                    data, n = no_watermark(raw) if raw else (None, 0)
                    if not n:
                        data = None
                if not data:
                    media.append({"type": "photo", "media": ph["file_id"]})
                    continue
            else:
                data = IMG_CACHE.get(ph["url"]) or safe(fetch, ph["url"], True)
                if not data:
                    continue
                if d.get("wm_checked") != WM_VER:
                    data, n = no_watermark(data)
            files[f"p{i}"] = data
            media.append({"type": "photo", "media": f"attach://p{i}"})
        d["wm_checked"] = WM_VER
        if WM_COUNT[0] > w0:
            d["wm"] = WM_COUNT[0] - w0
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


def new_draft(st, text, photos, src=None, hashes=None, dup=None):
    did = str(st["next"])
    st["next"] += 1
    opt, retail = find_prices(text)
    body = clean_text(text)
    if body:   # заголовок капсом → обычный, явные опечатки поставщика — исправить
        first, _, rest = body.partition("\n")
        body = fix_spelling(sentence_case(first) + ("\n" + rest if rest else ""))
    d = {"id": did, "src": src, "text": body, "opt": opt, "retail": retail, "v": 2, "photos": photos, "status": "new",
         "t": int(time.time()), "h": hashes or [], "dup": dup,
         "sim": [{"title": p["title"], "price": p["price"]} for p in similar_titles(first_line(body))]}
    d["sug"], d["why"] = suggest_for(d)
    d["price"] = d["sug"]
    items = find_items(text)
    if items:
        lines = set()
        for it in items:
            lines.add(it.pop("line"))
            lines.update(it.pop("lines", []))
        d["text"] = clean_text("\n".join(l for l in text.split("\n") if l not in lines)).strip()
        for it in items:
            it["price"] = item_price(it)
        d["items"] = items
        d["price"] = min(it["price"] for it in items)
    ai_polish(d, text, photos)
    if src:
        mark_done(st, src)
    st["drafts"][did] = d
    send_draft(st, d)
    return d


def first_photo(photos):
    ph = (photos or [None])[0]
    if not ph:
        return None
    if ph.get("url"):
        return IMG_CACHE.get(ph["url"]) or safe(fetch, ph["url"], True)
    return ph.get("file_id") and tg_file(ph["file_id"])


def ai_polish(d, text, photos):
    """ИИ оформляет пост: название, описание для покупателя, исправленные названия товаров."""
    try:
        import ai
        if not ai.enabled():
            return
        r = ai.format_post(text, [it["n"] for it in d.get("items") or []], first_photo(photos))
    except Exception as e:  # noqa: BLE001 — без ИИ просто оформим правилами
        print("ИИ недоступен:", e)
        return
    if not r:
        return
    lines = [l.strip() for l in r["lines"] if l.strip()]
    if d.get("items"):
        lines = lines[:2]
        for it, n in zip(d["items"], r["items"]):
            if n.strip():
                it["n"] = n.strip()
    d["text"] = "\n".join([r["title"].strip()] + lines)
    d["ai"] = 1
    d["ai_fixes"] = [x for x in r["fixes"] if x.strip()][:3]
    d["ai_warn"] = r["mismatch"].strip()
    d["sim"] = [{"title": p["title"], "price": p["price"]} for p in similar_titles(first_line(d["text"]))]


# ---------- отзывы ----------
REVIEW_TEXT = "Отзыв клиента 🤍"
REVIEW_MINUTES = 30
FONT_DIRS = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/liberation",
             "/usr/share/fonts/truetype/freefont", "/usr/share/fonts/dejavu"]


def font(names, size):
    from PIL import ImageFont
    for d in FONT_DIRS:
        for n in names:
            try:
                return ImageFont.truetype(os.path.join(d, n), size)
            except OSError:
                pass
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def wrap(draw, text, fnt, width):
    lines = []
    for para in text.split("\n"):
        words, cur = para.split(), ""
        for w in words:
            t = (cur + " " + w).strip()
            if draw.textlength(t, font=fnt) <= width:
                cur = t
            else:
                if cur:
                    lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def review_card(text):
    """Красивая карточка-отзыв из текста клиента (имя и номер не попадают)."""
    from PIL import Image, ImageDraw
    text = re.sub(r"\+?\d[\d\s()-]{8,}\d|@\w+|https?://\S+", "", text)
    text = re.sub(r"[ \t]{2,}", " ", EMOJI.sub("", text)).strip()   # эмодзи шрифт не рисует
    W = 1080
    img = Image.new("RGB", (W, W), (251, 248, 246))
    dr = ImageDraw.Draw(img)
    wine, gold, ink = (122, 24, 52), (191, 146, 64), (45, 30, 34)
    dr.rectangle((0, 0, W, 14), fill=wine)
    dr.rectangle((0, W - 14, W, W), fill=wine)
    dr.rectangle((40, 40, W - 40, W - 40), outline=gold, width=3)
    title = font(["DejaVuSerif-Bold.ttf", "LiberationSerif-Bold.ttf", "FreeSerifBold.ttf"], 56)
    dr.text((W / 2, 120), "Отзыв клиента", font=title, fill=wine, anchor="mm")
    dr.line((W / 2 - 90, 170, W / 2 + 90, 170), fill=gold, width=3)
    size = 46
    while size > 24:
        body = font(["DejaVuSerif.ttf", "LiberationSerif-Regular.ttf", "FreeSerif.ttf"], size)
        lines = wrap(dr, text, body, W - 220)
        lh = int(size * 1.4)
        if len(lines) * lh <= W - 420:
            break
        size -= 3
    q = font(["DejaVuSerif-Bold.ttf", "LiberationSerif-Bold.ttf"], 150)
    dr.text((110, 230), "«", font=q, fill=(232, 214, 180), anchor="mm")
    y = (W - len(lines) * lh) / 2 + 30
    for l in lines:
        dr.text((W / 2, y), l, font=body, fill=ink, anchor="mt")
        y += lh
    small = font(["DejaVuSans.ttf", "LiberationSans-Regular.ttf", "FreeSans.ttf"], 32)
    dr.text((W / 2, W - 105), "Napominanie Shop · napominanie-shop.ru", font=small, fill=gold, anchor="mm")
    b = io.BytesIO()
    img.save(b, "JPEG", quality=92)
    return b.getvalue()


def review_mode(st):
    return st.get("rev_until", 0) > time.time()


def review_draft(st, photos, note=""):
    did = str(st["next"])
    st["next"] += 1
    d = {"id": did, "kind": "review", "text": REVIEW_TEXT, "photos": photos, "status": "new",
         "t": int(time.time()), "price": None, "note": note}
    st["drafts"][did] = d
    send_draft(st, d)
    if review_mode(st):
        st["rev_until"] = time.time() + REVIEW_MINUTES * 60
    return d


def review_from_text(st, text):
    data = review_card(text)
    key = f"card:{uuid.uuid4().hex}"
    IMG_CACHE[key] = data
    return review_draft(st, [{"url": key}], "карточка из текста")


# ---------- отзывы с сайта (Firebase: inbox → проверка → reviews) ----------
_FB_DB = None


def fb_db():
    global _FB_DB
    if _FB_DB is None:
        try:
            idx = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
            _FB_DB = re.search(r'firebase:\s*"([^"]+)"', idx).group(1).rstrip("/")
        except Exception:  # noqa: BLE001
            _FB_DB = ""
    return _FB_DB


def fb(method, path, data=None):
    path, _, q = path.partition("?")
    url = f"{fb_db()}/{path}.json?auth={urllib.parse.quote(FB_SECRET)}" + (f"&{q}" if q else "")
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def stars_str(n):
    n = max(1, min(5, int(n or 5)))
    return "★" * n + "☆" * (5 - n)


def review_msg(key, r, state="new"):
    e = html.escape
    pid = r.get("pid") or 0
    prod = next((c for c in catalog() if c["id"] == pid), None) if pid else None
    head = {"new": "📝 <b>Новый отзыв с сайта</b>", "ok": "✅ <b>Отзыв на сайте</b>",
            "del": "🗑 <b>Отзыв удалён</b>", "off": "↩️ <b>Отзыв убран с сайта</b>"}[state]
    t = (f"{head}\n{stars_str(r.get('stars'))} ({r.get('stars')}/5)\n"
         f"Имя: <b>{e(str(r.get('name', ''))[:40])}</b>\n")
    if prod:
        t += f"Товар: <a href=\"{SITE}tovar/{pid}.html\">{e(prod['title'])}</a>\n"
    t += f"<blockquote>{e(str(r.get('text', ''))[:1000])}</blockquote>"
    if state == "new" and int(r.get("stars") or 5) <= 3:
        t += "\n⚠️ Низкая оценка — на сайт не попадёт. Клиенту предложили написать вам в Telegram/WhatsApp."
    return t


def review_kb(key, r, state="new"):
    if state == "new":
        row = [{"text": "🗑 Удалить", "callback_data": f"rdl:{key}"}]
        if int(r.get("stars") or 5) >= 4:
            row.insert(0, {"text": "✅ Опубликовать", "callback_data": f"rok:{key}"})
        return {"inline_keyboard": [row]}
    if state == "ok":
        return {"inline_keyboard": [[{"text": "🗑 Убрать с сайта", "callback_data": f"rrm:{key}"}]]}
    return {"inline_keyboard": []}


def check_site_reviews(st):
    if not FB_SECRET or not st.get("owner") or not fb_db():
        return
    inbox = fb("GET", "inbox") or {}
    sent = st.setdefault("rev_sent", {})
    for key, r in inbox.items():
        if key in sent or not isinstance(r, dict):
            continue
        m = api("sendMessage", chat_id=st["owner"], text=review_msg(key, r), parse_mode="HTML",
                disable_web_page_preview=True, reply_markup=review_kb(key, r))
        sent[key] = m["message_id"]
    for key in list(sent):                       # чистим память о давно обработанных
        if key not in inbox and len(sent) > 300:
            sent.pop(key, None)


def handle_review_cb(st, cq, act, key):
    mid = (cq.get("message") or {}).get("message_id")
    note = None
    if act == "rok":
        r = fb("GET", f"inbox/{key}")
        if not r:
            note = "Этот отзыв уже обработан"
        elif int(r.get("stars") or 0) < 4:
            note = "Отзыв с низкой оценкой не публикуется"
        else:
            fb("PUT", f"reviews/{key}", {"name": str(r.get("name", ""))[:40], "text": str(r.get("text", ""))[:1000],
                                         "stars": int(r.get("stars") or 5), "pid": int(r.get("pid") or 0),
                                         "t": r.get("t") or int(time.time() * 1000)})
            fb("DELETE", f"inbox/{key}")
            safe(api, "editMessageText", chat_id=st["owner"], message_id=mid, text=review_msg(key, r, "ok"),
                 parse_mode="HTML", disable_web_page_preview=True, reply_markup=review_kb(key, r, "ok"))
            note = "Опубликовано на сайте ✅"
    elif act == "rdl":
        r = fb("GET", f"inbox/{key}") or {}
        fb("DELETE", f"inbox/{key}")
        safe(api, "editMessageText", chat_id=st["owner"], message_id=mid, text=review_msg(key, r, "del") if r else "🗑 Отзыв удалён",
             parse_mode="HTML", disable_web_page_preview=True)
        note = "Удалено"
    elif act == "rrm":
        r = fb("GET", f"reviews/{key}") or {}
        fb("DELETE", f"reviews/{key}")
        safe(api, "editMessageText", chat_id=st["owner"], message_id=mid, text=review_msg(key, r, "off") if r else "↩️ Отзыв убран с сайта",
             parse_mode="HTML", disable_web_page_preview=True)
        note = "Убрано с сайта"
    safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text=note)


def list_site_reviews(st):
    if not FB_SECRET:
        return safe(api, "sendMessage", chat_id=st["owner"], text="Отзывы с сайта не подключены: нет секрета FIREBASE_SECRET.")
    revs = fb("GET", "reviews") or {}
    if not revs:
        return safe(api, "sendMessage", chat_id=st["owner"], text="На сайте пока нет опубликованных отзывов.")
    for key, r in sorted(revs.items(), key=lambda kv: -(kv[1].get("t") or 0))[:30]:
        safe(api, "sendMessage", chat_id=st["owner"], text=review_msg(key, r, "ok"), parse_mode="HTML",
             disable_web_page_preview=True, reply_markup=review_kb(key, r, "ok"))


def tg_file(file_id):
    f = safe(api, "getFile", file_id=file_id)
    if not isinstance(f, dict) or not f.get("file_path"):
        return None
    return safe(fetch, f"https://api.telegram.org/file/bot{TOKEN}/{f['file_path']}", True)


WM_COUNT = [0]


WM_VER = 2   # растёт при добавлении новых образцов логотипов: черновики проверяются заново


def no_watermark(data):
    """Убирает логотипы поставщиков (bot/wm/*.png). → (байты, сколько убрано)."""
    try:
        import watermark
    except Exception as ex:          # нет OpenCV — шлём как есть
        print("watermark off:", ex)
        return data, 0
    out, n = watermark.clean(data)
    WM_COUNT[0] += n
    return out, n


def tg_photo_hash(file_id):
    f = safe(api, "getFile", file_id=file_id)
    if not isinstance(f, dict) or not f.get("file_path"):
        return None
    data = safe(fetch, f"https://api.telegram.org/file/bot{TOKEN}/{f['file_path']}", True)
    return dhash(data) if data else None


def draft_from_forward(st, text, photos, src):
    hs = [h for h in (tg_photo_hash(p["file_id"]) for p in photos[:2]) if h is not None]
    dup = find_dup(st, hs, first_line(clean_text(text)))
    note = f"{dup[0]} — «{dup[1]}»" + (f" ({dup[2]})" if dup and dup[2] else "") if dup else None
    return new_draft(st, text, photos, src, hs, note)


# ---------- VK ----------
class VkError(Exception):
    pass


def vk(method, **params):
    params.update(access_token=VK_TOKEN, v=VK_V)
    body = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}).encode()
    req = urllib.request.Request(f"https://api.vk.com/method/{method}", data=body, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read())
    if "error" in data:
        e = data["error"]
        if e.get("error_code") == 6:      # слишком часто
            time.sleep(1)
            return vk(method, **{k: v for k, v in params.items() if k not in ("access_token", "v")})
        raise VkError(f"{method}: {e.get('error_code')} {e.get('error_msg')}")
    return data["response"]


_VK_GROUP = None


def vk_group():
    global _VK_GROUP
    if _VK_GROUP is None:
        r = vk("groups.getById")
        g = r["groups"][0] if isinstance(r, dict) else r[0]
        _VK_GROUP = g
    return _VK_GROUP


def contacts():
    try:
        text = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
        wa = re.search(r'whatsapp:\s*"(\d+)"', text).group(1)
        return f"+{wa[0]} {wa[1:4]} {wa[4:7]}-{wa[7:9]}-{wa[9:11]}"
    except Exception:  # noqa: BLE001
        return None


def vk_text(d):
    wa = contacts()
    order = f"Telegram @{OWNER_USERNAME}" + (f" · WhatsApp {wa}" if wa else "")
    return (caption(d) + f"\n\n🛒 Заказать: {order}\n"
            f"Все товары: {SITE.rstrip('/').replace('https://', '')}\n"
            f"Telegram-канал: t.me/{CHANNEL.lstrip('@')}")


def as_jpeg(data):
    """VK отклоняет часть файлов из Telegram — пересохраняем в обычный JPEG."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data)).convert("RGB")
        im.thumbnail((1600, 1600))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=90)
        return b.getvalue()
    except Exception:  # noqa: BLE001
        return data


def vk_upload(url, data, field="photo"):
    body, ctype = multipart({}, {field: as_jpeg(data)})
    req = urllib.request.Request(url, data=body, headers={"Content-Type": ctype})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def vk_photos(gid, d):
    """Загружает фото товара в VK. Возвращает вложения photo<owner>_<id>[_<key>].
    Ключ сообщества не умеет грузить фото на стену, поэтому при отказе
    используем загрузку «для сообщений» — такие фото тоже можно приложить к посту."""
    files = []
    for p in (d.get("photos") or [])[:6]:
        f = api("getFile", file_id=p["file_id"])
        files.append(fetch(f"https://api.telegram.org/file/bot{TOKEN}/{f['file_path']}", True))
    if not files:
        return []
    att = []
    try:
        srv = vk("photos.getWallUploadServer", group_id=gid)
        for data in files:
            up = vk_upload(srv["upload_url"], data)
            sv = vk("photos.saveWallPhoto", group_id=gid, photo=up["photo"], server=up["server"], hash=up["hash"])[0]
            att.append(f"photo{sv['owner_id']}_{sv['id']}")
        return att
    except VkError as e:
        if " 27 " not in str(e) and " 15 " not in str(e):
            raise
    srv = vk("photos.getMessagesUploadServer", peer_id=0)
    for data in files:
        try:
            up = vk_upload(srv["upload_url"], data)
        except Exception as e:  # noqa: BLE001
            raise VkError(f"загрузка файла: {e}")
        if not up.get("photo") or up.get("photo") == "[]":
            raise VkError(f"VK не принял файл: {str(up)[:150]}")
        sv = vk("photos.saveMessagesPhoto", photo=up["photo"], server=up["server"], hash=up["hash"])[0]
        key = f"_{sv['access_key']}" if sv.get("access_key") else ""
        att.append(f"photo{sv['owner_id']}_{sv['id']}{key}")
    return att


def vk_publish(st, d, retry=False):
    """Публикует товар в группу VK. Возвращает строку для отчёта владельцу.
    Если фото не загрузились — товар ставится в очередь и публикуется позже."""
    if not VK_TOKEN or not VK_POST:
        return None
    try:
        g = vk_group()
        gid = g["id"]
        try:
            att = vk_photos(gid, d)
        except Exception as e:  # noqa: BLE001
            print("  ! VK фото: " + str(e)[:300], file=sys.stderr)
            q = st.setdefault("vk_queue", {})
            n = q.get(d["id"], 0) + 1
            if n < 4 and d.get("photos"):
                q[d["id"]] = n
                return None if retry else (f"⏳ В VK пока не опубликовано: фото не загрузились "
                                           f"({html.escape(str(e)[:150])}). Попробую ещё раз позже.")
            q.pop(d["id"], None)
            att = []
        r = vk("wall.post", owner_id=-gid, from_group=1, message=vk_text(d), attachments=",".join(att) or None)
        st.get("vk_queue", {}).pop(d["id"], None)
        url = f"https://vk.com/wall-{gid}_{r['post_id']}"
        d["vk"] = url
        print(f"  VK ok: {url} ({len(att)} фото)")
        note = f"✅ VK: <a href=\"{url}\">пост в группе</a> — «{html.escape(first_line(d['text'])[:50])}»"
        if not att:
            note += "\n⚠️ Без фото — VK не дал их загрузить."
        return note
    except Exception as e:  # noqa: BLE001
        print("  ! VK: " + str(e)[:300], file=sys.stderr)
        if not retry:
            st.setdefault("vk_queue", {}).setdefault(d["id"], 1)
        return None if retry else f"⚠️ В VK не опубликовано: {html.escape(str(e)[:200])}. Попробую ещё раз позже."


def vk_retry(st):
    """Повторяет публикацию в VK для товаров из очереди."""
    if not VK_POST:
        st.pop("vk_queue", None)
        return
    for did in list(st.get("vk_queue", {})):
        d = st["drafts"].get(did)
        if not d or d.get("vk") or d.get("status") != "published":
            st["vk_queue"].pop(did, None)
            continue
        note = vk_publish(st, d, retry=True)
        if note and st.get("owner"):
            safe(api, "sendMessage", chat_id=st["owner"], text=note, parse_mode="HTML", disable_web_page_preview=True)


def vk_photo_test():
    """Пробует загрузить тестовую картинку в VK, ничего не публикуя."""
    try:
        from PIL import Image
        b = io.BytesIO()
        Image.new("RGB", (600, 600), (122, 24, 52)).save(b, "JPEG")
        data = b.getvalue()
    except Exception as e:  # noqa: BLE001
        return f"нет Pillow: {e}"
    steps = []
    try:
        srv = vk("photos.getMessagesUploadServer", peer_id=0)
        steps.append("сервер ✅")
        up = vk_upload(srv["upload_url"], data)
        steps.append("загрузка: " + html.escape(str(up)[:120]))
        sv = vk("photos.saveMessagesPhoto", photo=up["photo"], server=up["server"], hash=up["hash"])[0]
        steps.append(f"сохранено ✅ photo{sv.get('owner_id')}_{sv.get('id')}")
    except Exception as e:  # noqa: BLE001
        steps.append("❌ " + html.escape(str(e)[:200]))
    return "Тест фото VK:\n" + "\n".join(steps)


# ---------- сверка цен VK ↔ Telegram ----------
def price_set(text):
    """Все цены из строк с ценой: {2200} или {1400, 1650, 1950} для серии."""
    out = set()
    for line in (text or "").split("\n"):
        if not PRICE_LINE.search(line):
            continue
        if re.search(r"\bопт", line, re.I):
            continue
        l = re.sub(r"\(.*?\)", "", line)
        l = re.sub(r"\d+\s*(шт|гр|г|мл|см|мм|м|кг|л|стр)\b", "", l, flags=re.I)
        for v in re.findall(NUM, l):
            v = to_int(v)
            if 20 <= v <= 300000:
                out.add(v)
    return out


def best_photo(ph):
    sizes = ph.get("sizes") or []
    if not sizes:
        return ph.get("url") or ph.get("photo_604")
    return max(sizes, key=lambda z: z.get("width", 0) * z.get("height", 0)).get("url")


def vk_items():
    """Посты со стены и товары из раздела «Товары» группы: [{kind, title, text, prices, img, url}]."""
    g = vk_group()
    gid = g["id"]
    items, errors = [], []
    try:
        off = 0
        while off < 600:
            r = vk("wall.get", owner_id=-gid, count=100, offset=off)
            for post in r.get("items", []):
                text = post.get("text", "")
                imgs = [best_photo(a["photo"]) for a in post.get("attachments", []) if a.get("type") == "photo"]
                ps = price_set(text)
                if not ps or not imgs:
                    continue
                att, odd = [], False
                for a in post.get("attachments", []):
                    o = a.get(a.get("type"), {})
                    if a.get("type") in ("photo", "video", "doc", "audio") and "id" in o:
                        key = f"_{o['access_key']}" if o.get("access_key") else ""
                        att.append(f"{a['type']}{o['owner_id']}_{o['id']}{key}")
                    elif a.get("type") == "link" and o.get("url"):
                        att.append(o["url"])
                    else:
                        odd = True   # опрос, товар и т.п. — при правке потерялись бы, правим вручную
                items.append({"kind": "пост", "title": first_line(text), "prices": ps, "img": imgs[0],
                              "url": f"https://vk.com/wall-{gid}_{post['id']}",
                              "fix": None if odd or post.get("copy_history") else
                                     {"t": "wall", "gid": gid, "id": post["id"], "text": text, "att": ",".join(att)}})
            off += 100
            if off >= r.get("count", 0):
                break
    except Exception as e:  # noqa: BLE001
        errors.append(f"стена: {str(e)[:150]}")
    try:
        off = 0
        while off < 1000:
            r = vk("market.get", owner_id=-gid, count=200, offset=off, extended=1)
            for it in r.get("items", []):
                amount = it.get("price", {}).get("amount")
                if not amount:
                    continue
                img = it.get("thumb_photo")
                if it.get("photos"):
                    img = best_photo(it["photos"][0]) or img
                items.append({"kind": "товар", "title": it.get("title", ""), "prices": {int(amount) // 100},
                              "img": img, "url": f"https://vk.com/market-{gid}?w=product-{gid}_{it['id']}",
                              "fix": {"t": "market", "gid": gid, "id": it["id"], "name": it.get("title", ""),
                                      "desc": it.get("description", ""),
                                      "cat": (it.get("category") or {}).get("id"),
                                      "photos": [ph["id"] for ph in it.get("photos", []) if "id" in ph]}})
            off += 200
            if off >= r.get("count", 0):
                break
    except Exception as e:  # noqa: BLE001
        errors.append(f"товары: {str(e)[:150]}")
    return items, errors


def match_catalog(title, img_hash):
    best = None
    if img_hash is not None:
        for c in catalog():
            for h in c["h"]:
                dist = hd(h, img_hash)
                if dist <= DUP_DISTANCE and (best is None or dist < best[0]):
                    best = (dist, c)
    if best:
        return best[1]
    n = norm_title(title)
    if len(n) < 6:
        return None
    scored = [(difflib.SequenceMatcher(None, n, c["n"]).ratio(), c) for c in catalog()]
    scored = [x for x in scored if x[0] >= 0.82]
    return max(scored, key=lambda x: x[0])[1] if scored else None


def fmt_set(ps):
    return " / ".join(fmt(v) for v in sorted(ps))


def price_check(st):
    if not VK_TOKEN:
        return api("sendMessage", chat_id=st["owner"], text="VK не подключён.")
    safe(api, "sendMessage", chat_id=st["owner"], text="Сверяю цены VK и Telegram… это займёт пару минут ⏳")
    items, errors = vk_items()
    ch = CHANNEL.lstrip("@")
    same, diff, unknown, matched_ids, fixes = 0, [], 0, set(), []
    for it in items:
        h = None
        if it.get("img"):
            data = safe(fetch, it["img"], True)
            h = dhash(data) if data else None
        c = match_catalog(it["title"], h)
        if not c:
            unknown += 1
            continue
        matched_ids.add(c["id"])
        tg = price_set(c["d"]) or ({c["price"]} if c.get("price") else set())
        if not tg or tg == it["prices"]:
            same += 1
            continue
        if len(tg) == 1 and len(it["prices"]) == 1 and it.get("fix"):
            f = dict(it["fix"], old=next(iter(it["prices"])), new=next(iter(tg)), title=c["title"][:60])
            fixes.append(f)
        diff.append(f"• <b>{html.escape(c['title'][:60])}</b>\n"
                    f"   Telegram: {fmt_set(tg)} — <a href=\"https://t.me/{ch}/{c['id']}\">пост</a>\n"
                    f"   VK ({it['kind']}): {fmt_set(it['prices'])} — <a href=\"{it['url']}\">ссылка</a>")
    not_in_vk = len([c for c in catalog() if c["id"] not in matched_ids])
    head = (f"🔎 <b>Сверка цен VK ↔ Telegram</b>\n"
            f"Нашёл в VK с ценой: {len(items)}\n"
            f"✅ Цены совпадают: {same}\n"
            f"❗ Цены разные: {len(diff)}\n"
            f"❔ Не нашёл пару в Telegram: {unknown}\n"
            f"📭 Есть в Telegram, но нет в VK: {not_in_vk}")
    if errors:
        head += "\n⚠️ Не смог прочитать: " + html.escape("; ".join(errors))
    safe(api, "sendMessage", chat_id=st["owner"], text=head, parse_mode="HTML")
    chunk = ""
    for line in diff:
        if len(chunk) + len(line) > 3500:
            safe(api, "sendMessage", chat_id=st["owner"], text=chunk, parse_mode="HTML", disable_web_page_preview=True)
            chunk = ""
        chunk += line + "\n\n"
    if chunk:
        safe(api, "sendMessage", chat_id=st["owner"], text=chunk, parse_mode="HTML", disable_web_page_preview=True)
    st["vkfix"] = fixes
    if fixes:
        manual = len(diff) - len(fixes)
        safe(api, "sendMessage", chat_id=st["owner"],
             text=f"Могу поставить в VK цены из Telegram для {len(fixes)} шт." +
                  (f"\nЕщё {manual} — с несколькими ценами, их лучше поправить вручную по ссылкам." if manual else ""),
             reply_markup={"inline_keyboard": [[{"text": f"🛠 Исправить в VK ({len(fixes)})", "callback_data": "vkfix"}]]})


def replace_price(text, old, new):
    """Меняет old на new только в строках с ценой."""
    out, done = [], False
    for line in text.split("\n"):
        if PRICE_LINE.search(line) and not re.search(r"\bопт", line, re.I):
            def sub(m):
                nonlocal done
                if to_int(m.group(0)) == old:
                    done = True
                    return f"{new:,}".replace(",", " ")
                return m.group(0)
            line = re.sub(NUM, sub, line)
        out.append(line)
    return "\n".join(out), done


def apply_vk_fixes(st):
    fixes = st.pop("vkfix", None) or []
    ok, bad = [], []
    for f in fixes:
        try:
            if f["t"] == "wall":
                text, done = replace_price(f["text"], f["old"], f["new"])
                if not done:
                    raise VkError("не нашёл цену в тексте")
                vk("wall.edit", owner_id=-f["gid"], post_id=f["id"], message=text, attachments=f["att"] or None)
            else:
                if not f.get("photos") or not f.get("cat"):
                    raise VkError("нет фото или категории товара")
                vk("market.edit", owner_id=-f["gid"], item_id=f["id"], name=f["name"], description=f["desc"] or f["name"],
                   category_id=f["cat"], price=f["new"], main_photo_id=f["photos"][0],
                   photo_ids=",".join(map(str, f["photos"][1:5])) or None)
            ok.append(f"✅ {html.escape(f['title'])}: {fmt(f['old'])} → {fmt(f['new'])}")
        except Exception as e:  # noqa: BLE001
            bad.append(f"⚠️ {html.escape(f['title'])}: {html.escape(str(e)[:120])}")
        time.sleep(0.4)
    text = "\n".join(ok + bad) or "Нечего исправлять — запустите /sverka заново."
    if bad and any(" 27 " in b or " 15 " in b for b in bad):
        text += "\n\nVK не разрешает ключу группы менять это — исправьте вручную по ссылкам из сверки."
    for i in range(0, len(text), 3800):
        safe(api, "sendMessage", chat_id=st["owner"], text=text[i:i + 3800], parse_mode="HTML")


def vk_diag():
    """Разовая проверка способов загрузки фото (только в лог, ничего не публикует)."""
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (600, 600), (122, 24, 52)).save(b, "JPEG")
    data = b.getvalue()
    gid = vk_group()["id"]
    tries = [("msg peer0 photo", "photos.getMessagesUploadServer", {"peer_id": 0}, "photo"),
             ("msg nopeer photo", "photos.getMessagesUploadServer", {}, "photo"),
             ("msg peer0 file", "photos.getMessagesUploadServer", {"peer_id": 0}, "file"),
             ("msg peer-gid photo", "photos.getMessagesUploadServer", {"peer_id": -gid}, "photo"),
             ("doc wall", "docs.getWallUploadServer", {"group_id": gid}, "file"),
             ("doc msg", "docs.getMessagesUploadServer", {"type": "doc", "peer_id": 0}, "file")]
    for name, m, prm, field in tries:
        try:
            srv = vk(m, **prm)
            up = vk_upload(srv["upload_url"], data, field)
            print(f"  VKDIAG {name}: {str(up)[:200]}")
        except Exception as e:  # noqa: BLE001
            print(f"  VKDIAG {name}: ERR {str(e)[:200]}")


def vk_check():
    if not VK_TOKEN:
        return "VK не подключён: нет секрета VK_TOKEN."
    try:
        g = vk_group()
    except Exception as e:  # noqa: BLE001
        return f"⚠️ VK: ключ не работает — {html.escape(str(e)[:200])}"
    out = [f"✅ VK подключён: группа «{html.escape(g.get('name', ''))}» (vk.com/{g.get('screen_name', '')})"]
    # пустой пост: ничего не публикует, но показывает, есть ли право на стену
    try:
        vk("wall.post", owner_id=-g["id"], from_group=1)
        out.append("✅ Стена: доступ есть.")
    except Exception as e:  # noqa: BLE001
        m = str(e)
        ok = " 100 " in m or "empty" in m.lower()
        out.append("✅ Стена: доступ есть." if ok else f"⚠️ Стена: {html.escape(m[:160])}")
    # пустой товар: ничего не создаёт, но показывает, можно ли добавлять в «Товары»
    try:
        vk("market.add", owner_id=-g["id"])
        out.append("✅ Раздел «Товары»: доступ есть.")
    except Exception as e:  # noqa: BLE001
        m = str(e)
        ok = " 100 " in m
        out.append("✅ Раздел «Товары»: доступ есть." if ok else f"⚠️ Раздел «Товары»: {html.escape(m[:120])}")
    try:
        vk("photos.getWallUploadServer", group_id=g["id"])
        out.append("✅ Фото на стену: доступно.")
    except Exception as e:  # noqa: BLE001
        try:
            vk("photos.getMessagesUploadServer", peer_id=0)
            out.append("✅ Фото: загружу обходным путём.")
        except Exception as e2:  # noqa: BLE001
            out.append(f"⚠️ Фото: {html.escape(str(e)[:120])}; обход: {html.escape(str(e2)[:120])}")
    return "\n".join(out)


def clean_old_photos(st, d):
    """Стирает логотипы с фото уже присланного черновика: чистые фото грузим в Telegram заново
    (через чат владельца, сразу удаляя) и подменяем file_id."""
    d["wm_checked"] = WM_VER
    owner = st.get("owner")
    for ph in d.get("photos") or []:
        raw = ph.get("file_id") and tg_file(ph["file_id"])
        data, n = no_watermark(raw) if raw else (None, 0)
        if not n or not owner:
            continue
        m = safe(api, "sendPhoto", files={"photo": data}, chat_id=owner, disable_notification=True)
        if isinstance(m, dict) and m.get("photo"):
            ph["file_id"] = m["photo"][-1]["file_id"]
            d["wm"] = d.get("wm", 0) + n
            safe(api, "deleteMessage", chat_id=owner, message_id=m["message_id"])


def publish(st, d):
    cap = caption(d)
    if len(cap) > 1024:
        cap = cap[:1000].rsplit("\n", 1)[0] + "\n" + f"Цена: {fmt(d['price'])}"
    if d.get("photos") and d.get("src") and d.get("wm_checked") != WM_VER:
        clean_old_photos(st, d)      # черновик пришёл до появления очистки логотипов
    if d.get("photos"):
        media = [{"type": "photo", "media": p["file_id"]} for p in d["photos"][:10]]
        media[0]["caption"] = caption_html(d) if len(caption(d)) <= 1024 else cap
        media[0]["parse_mode"] = "HTML" if len(caption(d)) <= 1024 else None
        if not media[0]["parse_mode"]:
            del media[0]["parse_mode"]
        res = api("sendMediaGroup", chat_id=CHANNEL, media=media)
        mid = res[0]["message_id"]
    else:
        mid = api("sendMessage", chat_id=CHANNEL, text=caption_html(d), parse_mode="HTML")["message_id"]
    d["status"] = "published"
    d["post"] = mid
    ch = CHANNEL.lstrip("@")
    refresh(st, d, f"✅ <b>Опубликовано</b>: <a href=\"https://t.me/{ch}/{mid}\">пост в канале</a>\n"
                   f"<blockquote>{html.escape(cap)}</blockquote>\nНа сайте появится в течение нескольких минут.")
    st["publish_happened"] = True
    note = vk_publish(st, d)
    if note and st.get("owner"):
        safe(api, "sendMessage", chat_id=st["owner"], text=note, parse_mode="HTML",
             disable_web_page_preview=True,
             reply_parameters={"message_id": d.get("ctrl"), "allow_sending_without_reply": True} if d.get("ctrl") else None)


# ---------- обработка сообщений ----------

# ---------- статистика сайта ----------
def msk_day(off=0):
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + 3 * 3600 - off * 86400))


def views_snapshot(st):
    """Раз в день запоминаем общее число просмотров — чтобы считать «за сегодня / за неделю»."""
    day = msk_day()
    snap = st.setdefault("vsnap", {})
    if day in snap:
        return
    v = fb("GET", "views") or {}
    snap[day] = {"tot": sum(int(x) for x in v.values() if isinstance(x, (int, float))),
                 "by": {k: int(x) for k, x in v.items() if isinstance(x, (int, float))}}
    for k in sorted(snap)[:-40]:
        del snap[k]


def site_stats(st):
    e = html.escape
    v = fb("GET", "views") or {}
    cat = {c["id"]: c for c in catalog()}
    v = {int(k): int(x) for k, x in v.items() if str(k).isdigit() and int(k) in cat and isinstance(x, (int, float))}
    tot = sum(v.values())
    snap = st.get("vsnap", {})

    def since(days):
        base = snap.get(msk_day(days))
        return None if not base else tot - sum(x for k, x in base["by"].items() if k.isdigit() and int(k) in cat)

    def week_by():
        base = snap.get(msk_day(7)) or (snap[min(snap)] if snap else None)
        if not base:
            return {}
        return {k: x - int(base["by"].get(str(k), 0)) for k, x in v.items()}

    subs = fb("GET", "subs?shallow=true") or {}
    revs = fb("GET", "reviews?shallow=true") or {}
    stat = fb("GET", "stat") or {}
    days = stat.get("d") or {}

    def vsum(n, f="u"):
        keys = [msk_day(i) for i in range(n)]
        return sum(int((days.get(k) or {}).get(f, 0)) for k in keys)

    all_u = sum(int(v.get("u", 0)) for v in days.values() if isinstance(v, dict))
    all_n = sum(int(v.get("n", 0)) for v in days.values() if isinstance(v, dict))
    all_app = sum(int(v.get("app", 0)) for v in days.values() if isinstance(v, dict))
    lines = ["📊 <b>Статистика сайта</b>\n",
             "👥 <b>Посетители</b> (один человек = 1 раз в день)",
             f"   сегодня: <b>{vsum(1)}</b> · вчера: <b>{int((days.get(msk_day(1)) or {}).get('u', 0))}</b>",
             f"   за 7 дней: <b>{vsum(7)}</b> · за 30 дней: <b>{vsum(30)}</b>",
             f"   всего: <b>{all_u}</b>, из них новых: <b>{all_n}</b>"]
    if all_app:
        lines.append(f"📲 Заходили через значок на экране «Домой»: <b>{all_app}</b>")
    if days:
        lines.append(f"<i>   (считаю с {min(days)[8:10]}.{min(days)[5:7]})</i>")
    sto = stat.get("s") or {}
    if sto:
        names = {"her": "Для неё", "him": "Для него", "kids": "Детям", "home": "Для дома",
                 "namaz": "Для намаза", "aroma": "Аромат дома", "gift": "Ей в подарок"}
        per = {}
        for dv in sto.values():
            for k, n in (dv or {}).items():
                per[k] = per.get(k, 0) + int(n)
        lines.append("\n🎞 <b>Истории с акциями</b> (сколько человек открыли):")
        lines.append("   " + " · ".join(f"{names.get(k, k)}: <b>{per.get(k, 0)}</b>" for k in names))
    lines.append("")
    lines.append(f"👁 Просмотров товаров всего: <b>{tot}</b>")
    d0, d7 = since(0), since(7)
    if d0 is not None and len(snap) >= 2:
        lines.append(f"   сегодня: <b>{d0}</b>")
    if d7 is not None:
        lines.append(f"   за 7 дней: <b>{d7}</b>")
    lines.append(f"📦 Товаров смотрели: <b>{len(v)}</b> из {len(cat)}")
    lines.append(f"🔔 Подписаны на уведомления: <b>{len(subs)}</b>")
    lines.append(f"⭐ Отзывов на сайте: <b>{len(revs)}</b>")
    top = sorted(v.items(), key=lambda kv: -kv[1])[:10]
    if top:
        lines.append("\n🏆 <b>Самые просматриваемые:</b>")
        for i, (pid, n) in enumerate(top, 1):
            lines.append(f"{i}. <a href=\"https://napominanie-shop.ru/tovar/{pid}.html\">{e(cat[pid]['title'][:45])}</a> — {n}")
    wk = sorted(((k, x) for k, x in week_by().items() if x > 0), key=lambda kv: -kv[1])[:5]
    if wk and d7 is not None:
        lines.append("\n🔥 <b>Популярно за неделю:</b>")
        for pid, n in wk:
            lines.append(f"• {e(cat[pid]['title'][:45])} — +{n}")
    if not snap or len(snap) < 2:
        lines.append("\n<i>«Сегодня» и «за неделю» начну считать с завтрашнего дня.</i>")
    lines.append("\nПодробно по дням и источникам — в Яндекс Метрике.")
    api("sendMessage", chat_id=st["owner"], text="\n".join(lines), parse_mode="HTML", disable_web_page_preview=True)


# ---------- акция: анонс (закрытое фото) → в день старта удалить и выложить саму акцию ----------
PROMO_START = "2026-12-15T00:00:00+03:00"
PROMO_END = "2026-12-31T00:00:00+03:00"
PROMO_FOOT = ("<s>{old} ₽</s> → <b>{new} ₽</b> (выгода {save} ₽)\n"
              "⏳ Акция действует с 15 по 30 декабря.\n\n"
              "Заказать: {tg}{wa} 🤍\n"
              "<a href=\"https://napominanie-shop.ru\">napominanie-shop.ru</a>")


def _teaser(what):
    return ("🔒 <b>Скоро акция!</b>\n\n"
            f"Мы собрали для вас особенный набор {what} 🤍\n"
            "Что внутри и какая будет цена — откроем <b>15.12.2026</b>.\n\n"
            "🔔 Включите уведомления канала, чтобы не пропустить.\n\n"
            "<a href=\"https://napominanie-shop.ru\">napominanie-shop.ru</a>")


PROMOS = [
    {"key": "nabor-2026-12", "teaser_img": "img/promo/tg-teaser.jpg", "img": "img/promo/nabor.jpg",
     "teaser": _teaser("к Рамадану"), "old": "4 950", "new": "4 290", "save": "660",
     "head": "🎁 <b>АКЦИЯ! Подарочный набор «Рамадан для неё»</b>\n\n6 подарков в красивой упаковке — уже собрано за вас:",
     "items": ["Коврик-гобелен для намаза", "Книга «Будь сподвижницей»", "Аромасвеча Artemis с бантом",
               "Дуа и зикры на каждый день", "Открытка Eid Mubarak", "Пакет-конверт с лентой"]},
    {"key": "nabor-him-2026-12", "teaser_img": "img/promo/tg-teaser-him.jpg", "img": "img/promo/nabor-him.jpg",
     "teaser": _teaser("для мужчины"), "old": "5 650", "new": "4 890", "save": "760",
     "head": "🎁 <b>АКЦИЯ! Подарочный набор «Для него»</b>\n\n6 нужных вещей для мужчины — уже собрано за вас:",
     "items": ["Кольцо-счётчик для зикра Zikr Ring", "Книга «Будь сподвижником»", "Арафатка с бубенчиками",
               "Тюбетейка вязаная", "Чётки", "Мисвак"]},
    {"key": "nabor-kids-2026-12", "teaser_img": "img/promo/tg-teaser-kids.jpg", "img": "img/promo/nabor-kids.jpg",
     "teaser": _teaser("для детей"), "old": "2 890", "new": "2 490", "save": "400",
     "head": "🎁 <b>АКЦИЯ! Набор для детей «Учим алфавит»</b>\n\nРазвивающие игры с арабским алфавитом — радость и польза:",
     "items": ["Магнитный пазл «Алфавит»", "Книга-алфавит с фломастером", "Деревянная доска с арабским алфавитом",
               "Пазлы 4 в 1 в футляре", "Деревянное домино", "Сумка-коробка «Рамадан / Ид»"]},
    {"key": "nabor-home-2026-12", "teaser_img": "img/promo/tg-teaser-home.jpg", "img": "img/promo/nabor-home.jpg",
     "teaser": _teaser("для уютного дома"), "old": "4 420", "new": "3 790", "save": "630",
     "head": "🎁 <b>АКЦИЯ! Набор для дома «Уют Рамадана»</b>\n\nСвет, тепло и праздничное настроение в каждой комнате:",
     "items": ["Светильник «Луна» с мечетью", "Неоновая луна со звездой", "Подушки «Ramadan Kareem», 2 шт.",
               "Конфетница «Луна»", "Подвеска «Рамадан» 3 в 1", "Гирлянда-фонарики 2,5 м"]},
]


def _ts(iso):
    import datetime as _dt
    return _dt.datetime.fromisoformat(iso).timestamp()


def promo_photo(path, cap):
    with open(os.path.join(ROOT, path), "rb") as f:
        data = f.read()
    return api("sendPhoto", files={"photo": data}, chat_id=CHANNEL, caption=cap, parse_mode="HTML")["message_id"]


def promo_tick(st):
    if not st.get("owner"):
        return
    now = time.time()
    start, end = _ts(PROMO_START), _ts(PROMO_END)
    if now >= end:
        return
    allp = st.setdefault("promo", {})
    if now < start:
        posted = []
        for pr in PROMOS:
            p = allp.setdefault(pr["key"], {})
            if not p.get("teaser"):
                p["teaser"] = promo_photo(pr["teaser_img"], pr["teaser"])
                posted.append(pr["key"])
        if posted:
            safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML",
                 text=f"🔒 Анонсы акций выложены в канал ({len(posted)}). <b>15 декабря в 00:00</b> я удалю их "
                      "и выложу сами акции с фото наборов.")
        return
    wa = contacts()
    try:
        tg = "@" + re.search(r'telegram:\s*"([\w_]+)"', open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()).group(1)
    except Exception:  # noqa: BLE001
        tg = "в личные сообщения"
    done, failed = 0, 0
    for pr in PROMOS:
        p = allp.setdefault(pr["key"], {})
        if p.get("live"):
            continue
        cap = (pr["head"] + "\n" + "\n".join("• " + html.escape(i) for i in pr["items"]) + "\n\n" +
               PROMO_FOOT.format(old=pr["old"], new=pr["new"], save=pr["save"], tg=tg,
                                 wa=f" или WhatsApp {wa}" if wa else ""))
        p["live"] = promo_photo(pr["img"], cap)
        done += 1
        if p.get("teaser"):
            try:
                api("deleteMessage", chat_id=CHANNEL, message_id=p["teaser"])
            except Exception as e:  # noqa: BLE001
                failed += 1
                print("  ! promo delete:", e, file=sys.stderr)
    if done:
        note = f"🎁 Акции опубликованы в канале ({done})!"
        if failed:
            note += (f" Анонсы с замком ({failed}) удалить не получилось — у бота нет права удалять "
                     "сообщения. Удалите их вручную, пожалуйста.")
        else:
            note += " Анонсы с замком удалил."
        safe(api, "sendMessage", chat_id=st["owner"], text=note)



# ===================== ОСНОВНОЙ КАНАЛ @napominanie444 =====================
MAIN_CHANNEL = "@napominanie444"
MAIN_SLOTS = [(5, 0, "post"), (10, 0, "video"), (15, 0, "post"), (20, 0, "video")]   # по Москве
QUIZ_FROM, QUIZ_TO = (7, 30), (21, 30)      # викторина — в случайное время в этом окне
QUIZ_START_DAY = "2026-12-11"               # первая викторина (последняя была 09.12)
MSK = 3 * 3600
KIND_RU = {"post": "пост", "video": "видео"}
MAIN_JUNK = re.compile(
    r"подпис|подпиш|переходи|ссылка в (био|профиле|описании)|наш (канал|инстаграм)|instagram|инстаграм|"
    r"youtube|ютуб|tiktok|тикток|vk\.com|t\.me/(?!napominanie)|telegram\.me/(?!napominanie)", re.I)


def msk_now():
    return time.time() + MSK


def msk_fmt(ts, with_day=True):
    t = time.gmtime(ts + MSK)
    today = time.gmtime(msk_now())
    if not with_day:
        return time.strftime("%H:%M", t)
    if t.tm_yday == today.tm_yday and t.tm_year == today.tm_year:
        d = "сегодня"
    elif time.strftime("%Y-%m-%d", t) == time.strftime("%Y-%m-%d", time.gmtime(msk_now() + 86400)):
        d = "завтра"
    else:
        d = time.strftime("%d.%m", t)
    return f"{d} в {time.strftime('%H:%M', t)}"


def msk_ts(y, mo, d, h, mi):
    import calendar
    return calendar.timegm((y, mo, d, h, mi, 0)) - MSK


def ent_html(text, ents):
    """Текст + entities Telegram → HTML (с учётом UTF-16 смещений)."""
    if not text:
        return ""
    u = text.encode("utf-16-le")
    n = len(u) // 2
    tags = {"bold": ("<b>", "</b>"), "italic": ("<i>", "</i>"), "underline": ("<u>", "</u>"),
            "strikethrough": ("<s>", "</s>"), "spoiler": ("<tg-spoiler>", "</tg-spoiler>"),
            "code": ("<code>", "</code>"), "pre": ("<pre>", "</pre>"),
            "blockquote": ("<blockquote>", "</blockquote>"),
            "expandable_blockquote": ("<blockquote expandable>", "</blockquote>")}
    opens, closes = {}, {}
    for e in ents or []:
        t = e.get("type")
        if t == "text_link":
            pair = (f'<a href="{html.escape(e["url"], quote=True)}">', "</a>")
        elif t in tags:
            pair = tags[t]
        else:
            continue
        s, l = e["offset"], e["length"]
        opens.setdefault(s, []).append((l, pair[0], pair[1]))
    out, stack = [], []
    for i in range(n + 1):
        while stack and stack[-1][0] == i:
            out.append(stack.pop()[1])
        for l, o, c in sorted(opens.get(i, []), key=lambda x: -x[0]):
            out.append(o)
            stack.append((i + l, c))
            stack.sort(key=lambda x: -x[0])
        if i < n:
            out.append(html.escape(u[2 * i:2 * i + 2].decode("utf-16-le", "surrogatepass")))
    s = "".join(out)
    try:
        return s.encode("utf-16", "surrogatepass").decode("utf-16")
    except UnicodeDecodeError:
        return s


def main_clean(h):
    """Убираем рекламу чужих каналов: строки с подпиской, чужими @ и ссылками."""
    out = []
    for line in h.split("\n"):
        plain = re.sub(r"<[^>]+>", "", line)
        balanced = len(re.findall(r"<(?!/)[^>]+>", line)) == len(re.findall(r"</[^>]+>", line))
        if balanced and (MAIN_JUNK.search(plain) or MAIN_JUNK.search(line)):
            continue
        line = re.sub(r"(?<![\w/])@(?!napominanie)[A-Za-z]\w{3,}", "", line)
        out.append(line.rstrip())
    s = "\n".join(out)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s


def plain_len(h):
    return len(html.unescape(re.sub(r"<[^>]+>", "", h or "")))


def msg_media(msg):
    if msg.get("photo"):
        return {"type": "photo", "file_id": msg["photo"][-1]["file_id"]}
    for t in ("video", "animation", "document", "audio"):
        if msg.get(t):
            return {"type": t, "file_id": msg[t]["file_id"]}
    return None


def main_mode(st):
    return bool(st.get("main_mode"))


def main_new(st, media, h, src_note=""):
    mp = st.setdefault("mp", {})
    i = str(st.get("mp_seq", 0) + 1)
    st["mp_seq"] = int(i)
    kind = "video" if any(m["type"] in ("video", "animation") for m in media) else "post"
    d = {"id": i, "media": media, "html": main_clean(h), "orig": h, "kind": kind, "status": "new", "at": None, "prev": []}
    mp[i] = d
    main_preview(st, d)


def main_send(chat, d, silent=False):
    """Отправить пост (в канал или владельцу как превью). Возвращает список id сообщений."""
    h, media = d["html"], d["media"]
    ids = []
    long_cap = plain_len(h) > 1024
    cap = None if long_cap else (h or None)
    if not media:
        ids.append(api("sendMessage", chat_id=chat, text=h or "—", parse_mode="HTML",
                       disable_notification=silent)["message_id"])
        return ids
    if len(media) == 1:
        m = media[0]
        meth = {"photo": "sendPhoto", "video": "sendVideo", "animation": "sendAnimation",
                "document": "sendDocument", "audio": "sendAudio"}[m["type"]]
        ids.append(api(meth, chat_id=chat, **{m["type"]: m["file_id"]}, caption=cap,
                       parse_mode="HTML" if cap else None, disable_notification=silent)["message_id"])
    else:
        group = []
        for k, m in enumerate(media[:10]):
            it = {"type": m["type"] if m["type"] in ("photo", "video", "document", "audio") else "video", "media": m["file_id"]}
            if k == 0 and cap:
                it["caption"], it["parse_mode"] = cap, "HTML"
            group.append(it)
        ids += [x["message_id"] for x in api("sendMediaGroup", chat_id=chat, media=group, disable_notification=silent)]
    if long_cap:
        ids.append(api("sendMessage", chat_id=chat, text=h, parse_mode="HTML", disable_notification=silent)["message_id"])
    return ids


def main_kb(st, d):
    if d["status"] == "queued":
        return {"inline_keyboard": [
            [{"text": "⏰ Другое время", "callback_data": f"mt:{d['id']}"}, {"text": "🚀 Сейчас", "callback_data": f"mn:{d['id']}"}],
            [{"text": "✏️ Текст", "callback_data": f"me:{d['id']}"}, {"text": "↩️ Снять с очереди", "callback_data": f"mu:{d['id']}"}],
            [{"text": "❌ Удалить", "callback_data": f"md:{d['id']}"}]]}
    nxt = main_next_slot(st, d["kind"])
    rows = [[{"text": f"📅 В очередь — {msk_fmt(nxt)}", "callback_data": f"mq:{d['id']}"}],
            [{"text": "⏰ Другое время", "callback_data": f"mt:{d['id']}"}, {"text": "🚀 Сейчас", "callback_data": f"mn:{d['id']}"}],
            [{"text": "✏️ Текст", "callback_data": f"me:{d['id']}"}, {"text": "🧹 Без текста", "callback_data": f"mc:{d['id']}"}]]
    if d.get("orig") and d["orig"] != d["html"]:
        rows.append([{"text": "↩️ Вернуть исходный текст", "callback_data": f"mo:{d['id']}"}])
    rows.append([{"text": "🔁 Это видео" if d["kind"] == "post" else "🔁 Это пост", "callback_data": f"mk:{d['id']}"},
                 {"text": "❌ Удалить", "callback_data": f"md:{d['id']}"}])
    return {"inline_keyboard": rows}


def main_ctrl_text(st, d):
    head = f"📚 <b>Основной канал · {KIND_RU[d['kind']]} №{d['id']}</b>\n"
    if d["status"] == "queued":
        return head + f"📅 Выйдет <b>{msk_fmt(d['at'])}</b>"
    if d["status"] == "posted":
        return head + f"✅ Опубликован {msk_fmt(d['at'])}"
    if d["status"] == "deleted":
        return head + "❌ Удалён"
    note = "Выше — как пост будет выглядеть в канале.\n"
    if d.get("orig") and d["orig"] != d["html"]:
        note += "🧹 Я убрал из текста рекламу/ссылки чужих каналов.\n"
    note += "Чтобы изменить текст — ответьте на это сообщение новым текстом."
    return head + note


def main_preview(st, d):
    for mid in d.get("prev", []):
        safe(api, "deleteMessage", chat_id=st["owner"], message_id=mid)
    if d.get("ctrl"):
        safe(api, "deleteMessage", chat_id=st["owner"], message_id=d["ctrl"])
    d["prev"] = main_send(st["owner"], d, silent=True)
    d["ctrl"] = api("sendMessage", chat_id=st["owner"], text=main_ctrl_text(st, d), parse_mode="HTML",
                    reply_markup=main_kb(st, d), reply_parameters={"message_id": d["prev"][0], "allow_sending_without_reply": True})["message_id"]


def main_refresh(st, d):
    safe(api, "editMessageText", chat_id=st["owner"], message_id=d["ctrl"], text=main_ctrl_text(st, d),
         parse_mode="HTML", reply_markup=main_kb(st, d) if d["status"] in ("new", "queued") else {"inline_keyboard": []})


def main_busy(st):
    return {d["at"] for d in st.get("mp", {}).values() if d["status"] == "queued"}


def main_slots(kind=None, days=30, start=None):
    now = start or time.time() + 120
    t = time.gmtime(now + MSK)
    out = []
    for dd in range(days):
        for h, mi, k in MAIN_SLOTS:
            ts = msk_ts(t.tm_year, t.tm_mon, t.tm_mday, h, mi) + dd * 86400
            if ts > now and (kind is None or k == kind):
                out.append((ts, k))
    return sorted(out)


def main_next_slot(st, kind):
    busy = main_busy(st)
    for ts, k in main_slots(kind):
        if ts not in busy:
            return ts
    return time.time() + 3600


def main_publish(st, d):
    try:
        ids = main_send(MAIN_CHANNEL, d)
    except TgError as e:
        msg = str(e)
        hint = (" Добавьте бота администратором канала @napominanie444 с правом публикации."
                if re.search(r"not enough rights|chat not found|administrator|forbidden", msg, re.I) else "")
        safe(api, "sendMessage", chat_id=st["owner"], text=f"⚠️ Не получилось выложить {KIND_RU[d['kind']]} №{d['id']}: {msg[:150]}.{hint}")
        d["status"], d["at"] = "new", None
        main_refresh(st, d)
        return False
    d["status"], d["at"], d["chan_ids"] = "posted", time.time(), ids
    main_refresh(st, d)
    return True


def main_admin_check(st):
    """Раз в 6 часов, пока не получится: проверяем, что бот — администратор основного канала."""
    if st.get("mp_admin_ok") or time.time() - st.get("mp_admin_chk", 0) < 6 * 3600:
        return
    st["mp_admin_chk"] = time.time()
    ok = False
    try:
        me = api("getMe")
        m = api("getChatMember", chat_id=MAIN_CHANNEL, user_id=me["id"])
        ok = m.get("status") in ("administrator", "creator") and m.get("can_post_messages", True)
    except TgError:
        pass
    if ok:
        st["mp_admin_ok"] = True
        safe(api, "sendMessage", chat_id=st["owner"], text="✅ Я администратор @napominanie444 — могу выкладывать посты, видео и викторины.")
    else:
        safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML", text=(
            "⚠️ Чтобы я мог выкладывать в основной канал, добавьте меня администратором:\n"
            "@napominanie444 → Управление каналом → Администраторы → Добавить → найдите меня по имени → "
            "включите «Публикация сообщений», «Редактирование» и «Удаление сообщений» → Сохранить."))


SITE_NEWS = (
    "🌐 <b>Что нового на нашем сайте?</b>\n\n"
    "Дорогие братья и сёстры! Мы потихоньку делаем napominanie-shop.ru удобнее для вас 🤍\n\n"
    "✨ <b>Истории с акциями</b> — кружочки вверху сайта. 15 декабря там откроются 4 подарочных набора по особой цене\n\n"
    "🔔 <b>Уведомления о новинках</b> — нажмите одну кнопку, и сайт сам сообщит, когда появится новый товар\n\n"
    "📲 <b>Приложение на телефоне</b> — добавьте сайт на экран «Домой», и магазин всегда под рукой\n\n"
    "⭐ <b>Отзывы и оценки</b> — делитесь впечатлениями о покупках, нам это очень важно\n\n"
    "🛒 <b>Корзина</b> — соберите товары и отправьте весь заказ одним сообщением\n\n"
    "👉 <a href=\"https://napominanie-shop.ru\">napominanie-shop.ru</a>\n\n"
    "С любовью, команда Napominanie 🤍"
)


def site_news_draft(st):
    with open(os.path.join(ROOT, "img/promo/site-news.jpg"), "rb") as f:
        r = api("sendPhoto", files={"photo": f.read()}, chat_id=st["owner"], disable_notification=True)
    fid = r["photo"][-1]["file_id"]
    safe(api, "deleteMessage", chat_id=st["owner"], message_id=r["message_id"])
    safe(api, "sendMessage", chat_id=st["owner"],
         text="📝 Подготовил пост «Что нового на сайте» для канала. Нажмите «🚀 Сейчас» или «📅 В очередь» под ним.")
    main_new(st, [{"type": "photo", "file_id": fid}], SITE_NEWS)


REVIEW_CALL = (
    "⭐ <b>Дорогие покупатели!</b>\n\n"
    "Если вы уже заказывали у нас, пожалуйста, оставьте отзыв на нашем сайте 🤍\n\n"
    "Расскажите, как всё прошло:\n"
    "📦 как был упакован заказ\n"
    "🚚 как быстро дошла посылка\n"
    "✨ довольны ли вы качеством товара\n"
    "💬 как вам общение с нами\n\n"
    "Можно добавить фото и поставить оценку ⭐ Ваши отзывы помогают другим покупателям "
    "сделать выбор, а нам — становиться лучше.\n\n"
    "👉 <a href=\"https://napominanie-shop.ru/#otzyv\">Оставить отзыв</a>\n\n"
    "Джазакумуллаху хайран за доверие! 🤍"
)
REVIEW_KB = {"inline_keyboard": [[{"text": "⭐ Оставить отзыв", "url": "https://napominanie-shop.ru/#otzyv"}]]}


def review_call_draft(st):
    with open(os.path.join(ROOT, "img/promo/review-call.jpg"), "rb") as f:
        r = api("sendPhoto", files={"photo": f.read()}, chat_id=st["owner"], caption=REVIEW_CALL, parse_mode="HTML",
                reply_markup={"inline_keyboard": [
                    [{"text": "✅ Опубликовать в канал магазина", "callback_data": "rv1:pub"}],
                    [{"text": "❌ Не публиковать", "callback_data": "rv1:no"}]]})
    st["review_call"] = {"fid": r["photo"][-1]["file_id"], "mid": r["message_id"]}


def review_call_cb(st, cq, act):
    rc = st.get("review_call") or {}
    chat = cq["message"]["chat"]["id"]
    if act == "pub" and not rc.get("posted"):
        mid = api("sendPhoto", chat_id=CHANNEL, photo=rc["fid"], caption=REVIEW_CALL, parse_mode="HTML",
                  reply_markup=REVIEW_KB)["message_id"]
        rc["posted"] = mid
        note = "✅ Опубликовано в канале магазина"
    else:
        note = "✅ Уже опубликовано" if rc.get("posted") else "Хорошо, не публикую"
    safe(api, "editMessageReplyMarkup", chat_id=chat, message_id=cq["message"]["message_id"], reply_markup={"inline_keyboard": []})
    safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text=note)
    safe(api, "sendMessage", chat_id=chat, text=note)


# Разовая задача: перевыложить диффузоры и аромакомплекты (старые посты удалить)
REPOST = [  # (альбом в канале, новая подпись)
    ([1355, 1356, 1357, 1358, 1359], "<b>Диффузоры Aksa 50 мл (с тестером)</b>\nМаленький объём — удобно для подарка 🎁\n<b>Цена:</b> 260 ₽"),
    ([2207, 2208, 2209, 2210, 2211, 2212, 2213, 2214, 2215], "<b>Диффузоры Al Rayan</b> 🌿\n<b>Цена:</b> 500 ₽"),
    ([2198, 2199, 2200, 2201, 2202, 2203, 2204, 2205, 2206], "<b>Аромадиффузоры Aksa 125 мл</b>\nАроматы БРЕНД 🔥\n<b>Цена:</b> 1200 ₽"),
    ([2724, 2725], "<b>Аромакомплект диффузор + свеча</b> 🤩\n<b>Цена:</b> 900 ₽"),
    ([2726, 2727, 2728], "<b>Аромакомплект «Цветы»</b> 🌹\n<b>Цена:</b> 1000 ₽"),
    ([2729], "<b>Аромакомплект «Этно»</b>\n<b>Цена:</b> 1100 ₽"),
    ([2722, 2723], "<b>Аромакомплект 3в1 в подарочном пакете</b> 🎁\n<b>Цена:</b> 1200 ₽"),
    ([2730, 2731, 2732], "<b>Аромакомплект 3в1 в подарочном оформлении</b> 🎁\n<b>Цена:</b> 1300 ₽"),
]
REPOST_DUPS = [list(range(490, 499)), list(range(570, 580)), [1299, 1300, 1301], [1302]]  # старые дубли с другими ценами


def diff_repost(st):
    job = st.setdefault("diff_repost", {"done": []})
    new_ids, failed_del = [], []
    for album, cap in REPOST:
        if album[0] in job["done"]:
            continue
        res = api("copyMessages", chat_id=CHANNEL, from_chat_id=CHANNEL, message_ids=album, remove_caption=True)
        ids = [m["message_id"] for m in res]
        safe(api, "editMessageCaption", chat_id=CHANNEL, message_id=ids[0], caption=cap, parse_mode="HTML")
        new_ids.append(ids[0])
        job["done"].append(album[0])
        try:
            api("deleteMessages", chat_id=CHANNEL, message_ids=album)
        except TgError:
            failed_del.append(album[0])
        time.sleep(4)
    for album in REPOST_DUPS:
        try:
            api("deleteMessages", chat_id=CHANNEL, message_ids=album)
        except TgError:
            failed_del.append(album[0])
    job["new"] = job.get("new", []) + new_ids
    job["finished"] = True
    txt = f"🌿 Перевыложил в канал диффузоры и аромакомплекты: {len(new_ids)} шт., старые посты удалил."
    if failed_del:
        txt = (f"🌿 Перевыложил в канал диффузоры и аромакомплекты: {len(new_ids)} шт.\n\n"
               "⚠️ Старые посты удалить не смог — у меня нет права «Удалять сообщения» в канале. "
               "Удалите их вручную: " + ", ".join(f"t.me/{CHANNEL.lstrip('@')}/{i}" for i in failed_del))
    safe(api, "sendMessage", chat_id=st["owner"], text=txt, disable_web_page_preview=True)


# Разовая задача: наборы из товаров «Свет ислама» в канал магазина
SET_NOTE = ("\n\n🔄 Если какой-то вещи не окажется в наличии, заменим её на равноценную "
            "(такой же или большей стоимости) или пересчитаем цену — как вам удобнее.\n"
            "⏳ Акция до 30 декабря\n\n"
            "Заказать: @timaev_e или WhatsApp +7 988 092-96-96")
SVET_SETS = [
    ("img/promo/svet-namaz.jpg",
     "🕌 <b>Подарочный набор «Для намаза»</b>\n\n"
     "▫️ Коврик «Равза» в мединском стиле\n▫️ Коран 14×20 в шкатулке\n▫️ Чётки\n"
     "▫️ Аромадиффузор JoRi 100 мл\n▫️ Бахурница каменная\n▫️ Бахур Zaafaran в банке\n\n"
     "<b>Цена:</b> 7 090 ₽ (выгода 12%)"),
    ("img/promo/svet-aroma.jpg",
     "🌿 <b>Подарочный набор «Аромат дома»</b>\n\n"
     "▫️ Бахурница-сет с чашей и подносом\n▫️ Светильник с аромасвечой\n▫️ Бахур Satee Lattafa\n"
     "▫️ Плитки бахура\n▫️ Мыло Disaar парфюмированное\n▫️ Аромадиффузор JoRi 100 мл\n\n"
     "<b>Цена:</b> 6 490 ₽ (выгода 13%)"),
    ("img/promo/svet-gift.jpg",
     "🌸 <b>Подарочный набор «Для неё»</b>\nНежный подарок маме, сестре, супруге\n\n"
     "▫️ Набор: Коран, чётки и закладка\n▫️ Мягкий коврик с кожаными вставками\n▫️ Аромадиффузор JoRi 100 мл\n"
     "▫️ Мыло Disaar парфюмированное\n▫️ Светильник с аромасвечой\n▫️ Бахур Zaafaran в банке\n\n"
     "<b>Цена:</b> 8 590 ₽ (выгода 12%)"),
]


def svet_sets_post(st):
    done = st.setdefault("svet_sets", [])
    for path, cap in SVET_SETS:
        if path in done:
            continue
        promo_photo(path, cap + SET_NOTE)
        done.append(path)
        time.sleep(3)
    safe(api, "sendMessage", chat_id=st["owner"],
         text="🎁 Выложил в канал магазина 3 набора («Для намаза», «Аромат дома», «Для неё»). "
              "На сайте они в историях до 30 декабря.")


# Разовая задача: фонари из видео «Сундук сокровищ» — черновики с умеренной ценой
LAMP_DRAFTS = [  # (пост поставщика, кадры, текст с ценой поставщика, наша цена)
    (1802, ["1802-0", "1802-2", "1802-1"], "Фонарик-домик с мечетью\nЦвета: чёрный, белый\nСветится\n200/250₽", 290),
    (1799, ["1799-0", "1799-1"], "Золотой фонарик «Рамадан»\nСветится\n250/300₽", 350),
    (1801, ["1801-0", "1801-1", "1801-2"], "Фонарь-шестигранник со свечой\nЦвета: чёрный, бело-золотой\n400/450₽", 520),
    (1788, ["1788-1", "1788-0"], "Светодиодный фонарь «Рамадан»\nС арабской надписью\n650₽", 750),
    (1804, ["1804-0", "1804-2", "1803-1"], "Фонарик-домик со свечой\nЦвета: красный, золотой, белый\n200/250₽", 290),
    (1789, ["1789-0", "1789-1"], "Светильник-свеча\nЭлектронная свеча с мерцающим пламенем\n80/100₽", 130),
    (1790, ["1790-0", "1790-2"], "Хрустальный светильник\nС мерцающим светом\n200/250₽", 290),
]


def lamp_drafts(st):
    done = st.setdefault("lamp_drafts", [])
    safe(api, "sendMessage", chat_id=st["owner"],
         text="🏮 Фонари из видео «Сундука сокровищ» — черновики с умеренной наценкой. "
              "Проверьте цену и нажмите «✅ Опубликовать».")
    for pid, frames, text, price in LAMP_DRAFTS:
        if pid in done:
            continue
        photos = []
        for fr in frames:
            url = f"local:img/drafts/lamp-{fr}.jpg"
            with open(os.path.join(ROOT, "img/drafts", f"lamp-{fr}.jpg"), "rb") as f:
                IMG_CACHE[url] = f.read()
            photos.append({"url": url})
        d = new_draft(st, text, photos, src=f"ramadan_mubarak_sunduk/{pid}")
        d["price"] = price
        refresh(st, d)
        done.append(pid)
        time.sleep(2)


# ---------- план постов на день (bot/plan.json) ----------
PLAN_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plan.json")
PLAN_LATE = 6 * 3600      # если бот простаивал дольше — пост уже не присылаем
PLAN_KB = {"inline_keyboard": [[{"text": "🚀 Опубликовать в канал", "callback_data": "dc:pub"},
                                {"text": "❌ Не надо", "callback_data": "dc:no"}]]}


def cap_key(h):
    """Подпись без разметки и пробелов — чтобы узнать тот же самый пост."""
    return re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", "", h or "")))


def plan_items():
    try:
        with open(PLAN_PATH, encoding="utf-8") as f:
            items = json.load(f)
    except (OSError, ValueError):
        return []
    for it in items:
        it["ts"] = msk_ts(*map(int, re.fullmatch(r"(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d)", it["at"]).groups()))
    return sorted(items, key=lambda x: x["ts"])


def plan_unbatch(st):
    """Разово: убираем пачку, присланную заранее. Эти посты придут по одному, каждый в своё время."""
    if st.get("plan_unbatched"):
        return
    st["plan_unbatched"] = True
    for i, d in list(st.get("mp", {}).items()):
        if not d.get("plan") or d["status"] not in ("queued", "new"):
            continue
        for mid in d.get("prev", []) + ([d["ctrl"]] if d.get("ctrl") else []):
            safe(api, "deleteMessage", chat_id=st["owner"], message_id=mid)
        if d["plan"] in st.get("plan_seen", []):
            st["plan_seen"].remove(d["plan"])
        if d["html"] != d["orig"]:          # владелец успел поправить текст
            st.setdefault("plan_text", {})[d["plan"]] = d["html"]
        del st["mp"][i]


def plan_tick(st):
    """Когда подошло время поста из плана — присылаем его владельцу с кнопкой «Опубликовать»."""
    plan_unbatch(st)
    seen = st.setdefault("plan_seen", [])
    now = time.time()
    for it in plan_items():
        if it["id"] in seen or it["ts"] > now:
            continue
        h = st.get("plan_text", {}).get(it["id"], it["html"])
        if now - it["ts"] <= PLAN_LATE and cap_key(h) not in st.get("dc_caps", []):
            mid = main_send(st["owner"], {"html": h, "media": it["media"]})[0]
            safe(api, "editMessageReplyMarkup", chat_id=st["owner"], message_id=mid, reply_markup=PLAN_KB)
        seen.append(it["id"])
        del seen[:-400]
        save_state(st)


def main_tick(st):
    if not st.get("owner"):
        return
    safe(plan_tick, st)
    main_admin_check(st)
    if not st.get("quiz_demo_sent"):       # один раз показать владельцу пример викторины
        st["quiz_demo_sent"] = True
        safe(quiz_demo, st)
    if not st.get("site_news_draft"):      # один раз: готовый пост «Что нового на сайте»
        st["site_news_draft"] = True
        safe(site_news_draft, st)
    if not (st.get("diff_repost") or {}).get("finished"):
        try:
            diff_repost(st)
        except Exception as e:  # noqa: BLE001
            st.setdefault("diff_repost", {})["finished"] = True
            safe(api, "sendMessage", chat_id=st["owner"], text=f"⚠️ Перевыкладка диффузоров: ошибка {e}")
    if len(st.get("svet_sets", [])) < len(SVET_SETS) and not st.get("svet_sets_err"):
        try:
            svet_sets_post(st)
        except Exception as e:  # noqa: BLE001
            st["svet_sets_err"] = 1
            safe(api, "sendMessage", chat_id=st["owner"], text=f"⚠️ Наборы в канал: ошибка {e}")
    if not st.get("quiz_vk_demo") and (st.get("quiz") or {}).get("plan"):   # один раз: пример викторины для ВК
        st["quiz_vk_demo"] = True
        import random
        e, q, c, w, f = quiz_bank()[st["quiz"]["plan"]["q"]]
        opts = w[:] + [c]
        random.shuffle(opts)
        safe(api, "sendMessage", chat_id=st["owner"],
             text="Теперь в день викторины я буду присылать её и для ВК. Вот как это будет выглядеть 👇")
        safe(quiz_vk, st, f"{e} {q}", opts + ["Не знаю, но очень хочу узнать ответ"], f)
    if len(st.get("lamp_drafts", [])) < len(LAMP_DRAFTS) and not st.get("lamp_err"):
        try:
            lamp_drafts(st)
        except Exception as e:  # noqa: BLE001
            st["lamp_err"] = 1
            safe(api, "sendMessage", chat_id=st["owner"], text=f"⚠️ Фонари: ошибка {e}")
    if not st.get("review_call"):          # один раз: обращение «оставьте отзыв» на подтверждение
        st["review_call"] = {"tried": 1}
        safe(review_call_draft, st)
    if not st.get("site_story_sent"):      # один раз: картинка для истории (9:16)
        st["site_story_sent"] = True
        with open(os.path.join(ROOT, "img/promo/site-news-story.jpg"), "rb") as f:
            safe(api, "sendDocument", files={"document": f.read()}, chat_id=st["owner"],
                 caption="📱 Картинка для истории (9:16). Сохраните и выложите в историю канала, "
                         "внизу добавьте ссылку napominanie-shop.ru")
    if not st.get("opt_fix_done"):          # один раз: убрать оптовые цены из двух постов канала
        st["opt_fix_done"] = True
        done = []
        for mid, text, price in OPT_FIX:
            r = safe(api, "editMessageCaption", chat_id=CHANNEL, message_id=mid,
                     caption=caption_html({"text": text, "price": price}), parse_mode="HTML")
            done.append(f"{'✅' if r else '⚠️ не вышло:'} {html.escape(text.split(chr(10))[0])} — {fmt(price)} "
                        f"(t.me/{CHANNEL.lstrip('@')}/{mid})")
        trigger_site_update()
        safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML", disable_web_page_preview=True,
             text="🧾 Убрал из постов оптовую цену поставщика, поставил вашу цену по формуле:\n" + "\n".join(done)
                  + "\n\nЕсли хотите другую цену — отредактируйте пост в канале, сайт обновится сам.")
    if st.get("fix_4773_done") != 2:          # один раз: исправить названия книг в посте 4773
        st["fix_4773_done"] = 2
        d = {"text": "", "items": [{"n": n, "price": p} for n, p in FIX_4773]}
        r = safe(api, "editMessageCaption", chat_id=CHANNEL, message_id=4773,
                 caption=caption_html(d), parse_mode="HTML")
        trigger_site_update()
        safe(api, "sendMessage", chat_id=st["owner"], disable_web_page_preview=True,
             text=("✅" if r else "⚠️ Не вышло:") + " исправил названия книг в посте "
                  f"t.me/{CHANNEL.lstrip('@')}/4773 (цена у «Детям о Пророке Мухаммаде ﷺ» больше не переворачивается).")
    if not st.get("skmei_draft_sent") and st.get("owner"):   # один раз: акция на часы SKMEI (фото от владельца)
        st["skmei_draft_sent"] = True
        photos = []
        for k in range(1, 7):
            key = f"local:skmei/{k}"
            with open(os.path.join(ROOT, f"img/promo/skmei/{k}.jpg"), "rb") as fh:
                IMG_CACHE[key] = fh.read()
            photos.append({"url": key})
        did = str(st["next"]); st["next"] += 1
        d = {"id": did, "src": None, "v": 2, "photos": photos, "status": "new", "t": int(time.time()), "h": [],
             "opt": None, "retail": None, "price": 2000, "sug": 2000, "why": "цена акции", "sim": [], "dup": None,
             "wm_checked": WM_VER,
             "text": "⌚ Часы SKMEI — акция: любые модели по 2 000 ₽\n\n"
                     "• Мужские хронографы на стальном браслете — чёрный, серебристый и синий циферблат\n"
                     "• Женские на кожаном ремешке — серебро и золото\n"
                     "• Классические на кожаном ремешке — коричневый и чёрный\n"
                     "• Прямоугольные на стальном браслете — серебристые и чёрные\n\n"
                     "Выбирайте модель по фото и пишите, какие понравились 📸\n"
                     "Заказать: @timaev_e или WhatsApp +7 988 092-96-96 🤍\n"
                     "napominanie-shop.ru"}
        st["drafts"][did] = d
        send_draft(st, d)
    if not st.get("set4_sent") and st.get("owner"):   # один раз: набор 4 (4 картинки + 2 видео) — владельцу, кнопка «в канал»
        st["set4_sent"] = True
        safe(api, "sendMessage", chat_id=st["owner"],
             text="🤍 Новые посты для @napominanie444 — 4 картинки и 2 видео. Под каждым кнопка «Опубликовать в канал».")
        for name, cap in SET4:
            with open(os.path.join(ROOT, "posts/styled-4", name), "rb") as fh:
                data = fh.read()
            kind = "video" if name.endswith(".mp4") else "photo"
            safe(api, "sendVideo" if kind == "video" else "sendPhoto", files={kind: data}, chat_id=st["owner"],
                 parse_mode="HTML", caption=cap, reply_markup=PLAN_KB,
                 **({"supports_streaming": True} if kind == "video" else {}))
    if not st.get("sait_story_sent") and st.get("owner"):   # один раз: сторис «ещё больше на сайте»
        st["sait_story_sent"] = True
        with open(os.path.join(ROOT, "img/promo/sait/story.jpg"), "rb") as fh:
            data = fh.read()
        safe(api, "sendPhoto", files={"photo": data}, chat_id=st["owner"],
             caption="Сторис «Ещё больше — на нашем сайте» — выложите после сторис акции, прикрепите ссылку napominanie-shop.ru")
        safe(api, "sendDocument", files={"document": data}, chat_id=st["owner"],
             caption="То же — файл в полном качестве, для скачивания")
    if not st.get("promo3_sent") and st.get("owner"):   # один раз: акция — 2 альбома с кнопкой в оба канала + сторис
        st["promo3_sent"] = st["ozon_promo2_sent"] = st["ozon_promo_sent"] = True
        send_promo_pack(st)
    if not st.get("ozon_promo2_sent") and st.get("owner"):   # один раз: акция «доставка от 5000 ₽» — альбом владельцу
        st["ozon_promo2_sent"] = st["ozon_promo_sent"] = True
        if st.get("owner"):
            safe(api, "sendMessage", chat_id=st["owner"], text="🤍 Исправленный пост акции 👇 (доставка 7–10 дней). Если пришёл прежний вариант — его отклоните.")
        photos = []
        for k in range(1, 7):
            key = f"local:dostavka/{k}"
            with open(os.path.join(ROOT, f"img/promo/dostavka/{k}.jpg"), "rb") as fh:
                IMG_CACHE[key] = fh.read()
            photos.append({"url": key})
        did = str(st["next"]); st["next"] += 1
        d = {"id": did, "src": None, "v": 2, "photos": photos, "status": "new", "t": int(time.time()), "h": [],
             "opt": None, "retail": None, "price": None, "sug": None, "why": "акция", "sim": [], "dup": None,
             "wm_checked": WM_VER,
             "text": "Бесплатная доставка от 5 000 ₽\n"
                     "Акция 3 дня — до понедельника, 4 января\n\n"
                     "Рамадан уже через несколько недель, ин шаа Аллах. Время подготовить дом и подарки для близких заранее.\n\n"
                     "Коврик плюшевый, 70×130 см — 3 000 ₽\n"
                     "Бахурница люкс — 1 500 ₽\n"
                     "Аромакомплект 3 в 1, подарочная коробка — 1 300 ₽\n"
                     "Светильник «Рамадан» — 1 350 ₽\n"
                     "Чаша на светильнике с луной — 1 650 ₽\n"
                     "Лукумница с полумесяцем — 1 150 ₽\n\n"
                     "Доставка через Ozon, 7–10 дней.\n"
                     "Каталог: napominanie-shop.ru\n\n"
                     "Заказ: @timaev_e · WhatsApp +7 988 092-96-96"}
        st["drafts"][did] = d
        send_draft(st, d)
    if not st.get("donate_post3_sent") and st.get("owner"):  # один раз: пост о поддержке с упоминанием кнопки — владельцу на проверку
        st["donate_post3_sent"] = st["donate_post2_sent"] = st["donate_post_sent"] = True
        with open(os.path.join(ROOT, "img/posts/donate3.jpg"), "rb") as f, \
                open(os.path.join(ROOT, "img/posts/donate3.html"), encoding="utf-8") as c:
            safe(api, "sendMessage", chat_id=st["owner"],
                 text="🤍 Окончательный вариант поста о поддержке 👇 Прежние варианты можно отклонить кнопкой «Не надо».")
            safe(api, "sendPhoto", files={"photo": f.read()}, chat_id=st["owner"], parse_mode="HTML",
                 caption=c.read().strip(), reply_markup=PLAN_KB)
    if not st.get("donate_post2_sent") and st.get("owner"):  # один раз: новый вариант поста о поддержке — владельцу на проверку
        st["donate_post2_sent"] = True
        st["donate_post_sent"] = True
        with open(os.path.join(ROOT, "img/posts/donate2.jpg"), "rb") as f, \
                open(os.path.join(ROOT, "img/posts/donate2.html"), encoding="utf-8") as c:
            safe(api, "sendMessage", chat_id=st["owner"],
                 text="🤍 Новый вариант поста о поддержке 👇 Прежний можно отклонить кнопкой «Не надо».")
            safe(api, "sendPhoto", files={"photo": f.read()}, chat_id=st["owner"], parse_mode="HTML",
                 caption=c.read().strip(), reply_markup=PLAN_KB)
    if not st.get("donate_post_sent") and st.get("owner"):  # один раз: пост о поддержке канала — владельцу на проверку
        st["donate_post_sent"] = True
        with open(os.path.join(ROOT, "img/posts/donate.jpg"), "rb") as f, \
                open(os.path.join(ROOT, "img/posts/donate.html"), encoding="utf-8") as c:
            safe(api, "sendPhoto", files={"photo": f.read()}, chat_id=st["owner"], parse_mode="HTML",
                 caption=c.read().strip(), reply_markup=PLAN_KB)
    if st.get("sufyan_post_sent") != 2 and st.get("owner"):  # один раз: пост о Суфьяне ибн Уяйне (фото от владельца)
        st["sufyan_post_sent"] = 2
        with open(os.path.join(ROOT, "img/posts/sufyan_post2.jpg"), "rb") as f, \
                open(os.path.join(ROOT, "img/posts/sufyan.html"), encoding="utf-8") as c:
            safe(api, "sendPhoto", files={"photo": f.read()}, chat_id=st["owner"],
                 parse_mode="HTML", caption=c.read().strip())
    if not st.get("sufyan_published") and st.get("owner"):  # один раз: владелец одобрил — публикуем в основной канал
        st["sufyan_published"] = True
        with open(os.path.join(ROOT, "img/posts/sufyan_post2.jpg"), "rb") as f, \
                open(os.path.join(ROOT, "img/posts/sufyan.html"), encoding="utf-8") as c:
            m = safe(api, "sendPhoto", files={"photo": f.read()}, chat_id=MAIN_CHANNEL,
                     parse_mode="HTML", caption=c.read().strip())
        link = f"t.me/{MAIN_CHANNEL.lstrip('@')}/{m['message_id']}" if isinstance(m, dict) and m.get("message_id") else None
        safe(api, "sendMessage", chat_id=st["owner"], disable_web_page_preview=True,
             text=f"✅ Пост о Суфьяне ибн Уяйне опубликован: {link}" if link
             else "⚠️ Не получилось опубликовать пост о Суфьяне в канал — проверьте права бота в канале.")
    if not st.get("rq_preview_sent") and st.get("owner"):   # один раз: серия «Рамадан» владельцу на проверку
        st["rq_preview_sent"] = True
        safe(rq_send_preview, st)
    if not st.get("roman_watch_posted") and st.get("owner"):   # один раз: часы с римскими цифрами, 4000 ₽ — сразу в канал (по просьбе владельца)
        st["roman_watch_posted"] = True
        photos = []
        for k in (1, 2):
            key = f"local:roman/{k}"
            with open(os.path.join(ROOT, f"img/promo/roman/{k}.jpg"), "rb") as fh:
                IMG_CACHE[key] = fh.read()
            photos.append({"url": key})
        did = str(st["next"]); st["next"] += 1
        d = {"id": did, "src": None, "v": 2, "photos": photos, "status": "new", "t": int(time.time()), "h": [],
             "opt": None, "retail": None, "price": 4000, "sug": 4000, "why": "цена владельца", "sim": [], "dup": None,
             "wm_checked": WM_VER, "ai": 1,
             "text": "⌚ Женские часы с римскими цифрами\n"
                     "✨ Квадратный корпус и стальной браслет\n"
                     "🕰 Светлый циферблат с римскими цифрами\n"
                     "🎨 Два цвета: золотистый и серебристый\n"
                     "🎁 Элегантный подарок для себя и близких"}
        st["drafts"][did] = d
        send_draft(st, d)
        if len(d["photos"]) == 2 and all(p.get("file_id") for p in d["photos"]):
            safe(publish, st, d)
    if not st.get("harameen_posted") and st.get("owner"):   # один раз: часы Al-Harameen, 7500 ₽ — фото + видео в канал магазина
        st["harameen_posted"] = True
        cap = ("⌚ <b>Часы Al-Harameen</b>\n"
               "✨ Золотистый корпус и стальной браслет\n"
               "🕰 Арабские цифры на циферблате\n"
               "📟 Двойной дисплей: стрелки и электронное табло с датой\n"
               "🎁 Достойный подарок для себя и близких\n\n"
               "Цена: 7 500 ₽")
        with open(os.path.join(ROOT, "img/promo/harameen/cover.jpg"), "rb") as a, \
                open(os.path.join(ROOT, "img/promo/harameen/video.mp4"), "rb") as b:
            files = {"p0": a.read(), "v0": b.read()}
        res = safe(api, "sendMediaGroup", files=files, chat_id=CHANNEL,
                   media=[{"type": "photo", "media": "attach://p0", "caption": cap, "parse_mode": "HTML"},
                          {"type": "video", "media": "attach://v0", "width": 1072, "height": 1920,
                           "supports_streaming": True}])
        ch = CHANNEL.lstrip("@")
        safe(api, "sendMessage", chat_id=st["owner"], disable_web_page_preview=True,
             text=f"✅ Часы Al-Harameen (7 500 ₽) выложены: t.me/{ch}/{res[0]['message_id']}\nНа сайте появятся через несколько минут."
             if res else "⚠️ Не получилось выложить часы Al-Harameen — напишите Claude.")
        if res:
            st["publish_happened"] = True
    if not st.get("surprise_box_draft") and st.get("owner"):   # один раз: коробка «Сюрприз» (опт 64 / розница 80) — черновик на проверку
        st["surprise_box_draft"] = True
        photos = []
        for k in range(1, 7):
            key = f"local:surprise/{k}"
            with open(os.path.join(ROOT, f"img/promo/surprise/{k}.jpg"), "rb") as fh:
                IMG_CACHE[key] = fh.read()
            photos.append({"url": key})
        did = str(st["next"]); st["next"] += 1
        d = {"id": did, "src": None, "v": 2, "photos": photos, "status": "new", "t": int(time.time()), "h": [],
             "opt": 64, "retail": 80, "sim": [], "dup": None, "wm_checked": WM_VER, "ai": 1,
             "text": "🎁 Коробка «Сюрприз» к Рамадану и Иду\n"
                     "📐 Размер: 11×6×25 см\n"
                     "⚖️ Вмещает до 550 г сладостей и подарков\n"
                     "🎨 Несколько дизайнов на выбор\n"
                     "✨ Красивая упаковка для детских подарков к празднику"}
        d["sug"], d["why"] = suggest_for(d)
        d["price"] = d["sug"]
        st["drafts"][did] = d
        send_draft(st, d)
    if not st.get("quiz_dedup_v1") and st.get("owner"):   # один раз: перепроверить запланированную викторину на повторы
        st["quiz_dedup_v1"] = True
        qz = st.setdefault("quiz", {})
        p = qz.get("plan")
        bank = quiz_bank()
        skipped = []
        while p and not p.get("posted") and quiz_dup(st, bank[p["q"]][1], bank[p["q"]][2], ):
            skipped.append(bank[p["q"]][1])
            qz.setdefault("used", []).append(p["q"])
            quiz_next(st, p["day"])
            p = qz.get("plan")
        safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML",
             text="🧩 <b>Проверка викторин на повторы включена.</b>\nТеперь перед каждой викториной я сверяю вопрос со всеми, "
                  "что уже выходили в @napominanie444, и похожие пропускаю."
                  + (("\n\nПропустил запланированные (уже были похожие):\n" + "\n".join("• " + html.escape(x) for x in skipped))
                     if skipped else ""))
    if not st.get("site_link_story_sent"):  # один раз: история «каталог на сайте» с местом под ссылку
        st["site_link_story_sent"] = True
        with open(os.path.join(ROOT, "img/promo/site-link-story.jpg"), "rb") as f:
            safe(api, "sendDocument", files={"document": f.read()}, chat_id=st["owner"],
                 caption="📱 История «Весь каталог на сайте» (9:16). Пунктирная рамка внизу — "
                         "место для стикера-ссылки napominanie-shop.ru (в Telegram и ВК: стикер «Ссылка»)")
    for d in sorted(st.get("mp", {}).values(), key=lambda x: x.get("at") or 0):
        if d["status"] == "queued" and d["at"] <= time.time():
            main_publish(st, d)
    # вечером напоминаем, если на завтра не хватает постов
    t = time.gmtime(msk_now())
    day = time.strftime("%Y-%m-%d", t)
    if t.tm_hour == 21 and st.get("mp_remind") != day:
        st["mp_remind"] = day
        busy = main_busy(st) | {it["ts"] for it in plan_items()}
        tday = time.strftime("%Y-%m-%d", time.gmtime(msk_now() + 86400))
        tomorrow = [(ts, kk) for ts, kk in main_slots(days=3) if time.strftime("%Y-%m-%d", time.gmtime(ts + MSK)) == tday]
        miss = [f"{msk_fmt(ts, False)} — {KIND_RU[kk]}" for ts, kk in tomorrow if ts not in busy]
        if miss:
            safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML",
                 text="📚 <b>Основной канал:</b> на завтра в очереди не хватает:\n" + "\n".join("• " + m for m in miss) +
                      "\n\nПришлите посты и видео сюда (режим /kanal).")
    main_quiz_tick(st)
    rq_tick(st)


def main_queue_list(st):
    q = sorted((d for d in st.get("mp", {}).values() if d["status"] == "queued"), key=lambda x: x["at"])
    qz = st.get("quiz", {}).get("plan")
    lines = ["📚 <b>Очередь основного канала</b>\n"]
    if not q:
        lines.append("Пока пусто. Включите /kanal и присылайте посты и видео.")
    for d in q[:30]:
        lines.append(f"• {msk_fmt(d['at'])} — {KIND_RU[d['kind']]} №{d['id']}")
    if qz and not qz.get("done"):
        lines.append(f"\n🧩 Викторина: {msk_fmt(qz['at'])}")
    api("sendMessage", chat_id=st["owner"], text="\n".join(lines), parse_mode="HTML")


def main_time_kb(st, d):
    busy = main_busy(st)
    rows, row = [], []
    for ts, k in main_slots(d["kind"], days=4)[:8]:
        if ts in busy and ts != d.get("at"):
            continue
        row.append({"text": msk_fmt(ts), "callback_data": f"ms:{d['id']}:{int(ts)}"})
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([{"text": "↩️ Назад", "callback_data": f"mb:{d['id']}"}])
    return {"inline_keyboard": rows}


def parse_when(text):
    """«21:30», «завтра 9:00», «12.12 18:00» → timestamp (по Москве)."""
    m = re.search(r"(\d{1,2})[:.](\d{2})\s*$", text.strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    t = time.gmtime(msk_now())
    y, mo, d = t.tm_year, t.tm_mon, t.tm_mday
    dm = re.search(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?\s+\d{1,2}[:.]\d{2}", text)
    if dm:
        d, mo = int(dm.group(1)), int(dm.group(2))
        if dm.group(3):
            y = int(dm.group(3)) + (2000 if len(dm.group(3)) == 2 else 0)
        elif mo < t.tm_mon:
            y += 1
        return msk_ts(y, mo, d, h, mi)
    ts = msk_ts(y, mo, d, h, mi)
    if re.search(r"завтра", text, re.I):
        ts += 86400
    elif ts < time.time():
        ts += 86400
    return ts


def main_handle_cb(st, cq, act, i, arg=None):
    d = st.get("mp", {}).get(i)
    ans = lambda t=None: safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text=t)
    if not d or d["status"] in ("posted", "deleted"):
        return ans("Этот пост уже обработан")
    if act == "mq":
        d["at"], d["status"] = main_next_slot(st, d["kind"]), "queued"
        main_refresh(st, d)
        return ans(f"В очереди: {msk_fmt(d['at'])}")
    if act == "mn":
        ans("Публикую…")
        main_publish(st, d)
        return
    if act == "mt":
        safe(api, "editMessageReplyMarkup", chat_id=st["owner"], message_id=d["ctrl"], reply_markup=main_time_kb(st, d))
        st["await"][str(d["ctrl"])] = [i, "mtime"]
        return ans("Выберите время или ответьте на сообщение временем, например 21:30 или 12.12 18:00")
    if act == "ms":
        d["at"], d["status"] = int(arg), "queued"
        main_refresh(st, d)
        return ans(f"Выйдет {msk_fmt(d['at'])}")
    if act == "mb":
        main_refresh(st, d)
        return ans()
    if act == "mu":
        d["status"], d["at"] = "new", None
        main_refresh(st, d)
        return ans("Снято с очереди")
    if act == "me":
        st["await"][str(d["ctrl"])] = [i, "mtext"]
        safe(api, "sendMessage", chat_id=st["owner"], text="Ответьте на сообщение с кнопками новым текстом — можно с жирным, курсивом и цитатами 👆",
             reply_parameters={"message_id": d["ctrl"], "allow_sending_without_reply": True})
        return ans()
    if act in ("mc", "mo"):
        d["html"] = "" if act == "mc" else d["orig"]
        main_preview(st, d)
        return ans("Готово")
    if act == "mk":
        d["kind"] = "post" if d["kind"] == "video" else "video"
        if d["status"] == "queued":
            d["at"] = main_next_slot(st, d["kind"])
        main_refresh(st, d)
        return ans("Тип изменён")
    if act == "md":
        d["status"] = "deleted"
        for mid in d.get("prev", []):
            safe(api, "deleteMessage", chat_id=st["owner"], message_id=mid)
        main_refresh(st, d)
        return ans("Удалено")
    ans()


def main_on_reply(st, d, kind, msg):
    text = msg.get("text") or msg.get("caption") or ""
    if kind == "mtime":
        ts = parse_when(text)
        if not ts or ts < time.time():
            safe(api, "sendMessage", chat_id=st["owner"], text="Не понял время. Пример: 21:30, завтра 9:00 или 12.12 18:00")
            return
        d["at"], d["status"] = ts, "queued"
        main_refresh(st, d)
        safe(api, "sendMessage", chat_id=st["owner"], text=f"Готово, выйдет {msk_fmt(ts)} 👆", disable_notification=True)
        return
    h = ent_html(text, msg.get("entities") or msg.get("caption_entities"))
    d["html"] = d["orig"] = h
    main_preview(st, d)


def main_flush(st, force=False):
    for gid, a in list(st.setdefault("mp_alb", {}).items()):
        if force or time.time() - a["t"] > 3:
            del st["mp_alb"][gid]
            main_new(st, a["media"], a["html"])


def main_on_message(st, msg):
    """Сообщение владельца в режиме основного канала (или видео). True — обработано."""
    media = msg_media(msg)
    text = msg.get("text") or msg.get("caption") or ""
    h = ent_html(text, msg.get("entities") or msg.get("caption_entities"))
    gid = msg.get("media_group_id")
    if media and gid:
        a = st.setdefault("mp_alb", {}).setdefault(gid, {"media": [], "html": "", "t": 0})
        a["media"].append(media)
        a["html"] = a["html"] or h
        a["t"] = time.time()
        return True
    if media or (text and not text.startswith("/")):
        main_new(st, [media] if media else [], h)
        return True
    return False


# ---------- викторины ----------
def channel_polls(st, force=False):
    """Вопросы всех викторин, которые уже выходили в @napominanie444 (с публичной страницы канала; кэш на 6 часов)."""
    c = st.get("chan_polls") or {}
    if not force and c.get("t", 0) > time.time() - 6 * 3600 and c.get("q"):
        return c["q"]
    found, before = {}, None
    for _ in range(60):
        try:
            page = fetch(f"https://t.me/s/{MAIN_CHANNEL.lstrip('@')}" + (f"?before={before}" if before else ""))
        except Exception:  # noqa: BLE001
            break
        ids = [int(x) for x in re.findall(r'data-post="[^/"]+/(\d+)"', page)]
        if not ids:
            break
        for m in re.finditer(r'data-post="[^/"]+/(\d+)"(.*?)(?=data-post=|\Z)', page, re.S):
            q = re.search(r'tgme_widget_message_poll_question">(.*?)</div>', m.group(2), re.S)
            if q:
                found[m.group(1)] = html.unescape(re.sub(r"<[^>]+>", "", q.group(1))).strip()
        nb = min(ids)
        if before and nb >= before:
            break
        before = nb
    if found:
        st["chan_polls"] = {"t": time.time(), "q": found}
    return found or c.get("q") or {}


def quiz_taken(st, skip_q=None):
    """Уже звучавшие вопросы: из канала + серия «Рамадан» (опубликованные и запланированные)."""
    qs = list(channel_polls(st).values())
    rq = st.get("rq") or {}
    for k, it in (rq.get("items") or {}).items():
        if int(k) > 0 and it.get("st") in ("posted", "sched"):
            try:
                qs.append(rq_bank().QUIZ[int(k) - 1][1])
            except IndexError:
                pass
    return [q for q in qs if q != skip_q]


def quiz_dup(st, q, ans, skip_q=None):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from quiz_sim import quiz_similar
    return next((t for t in quiz_taken(st, skip_q) if quiz_similar(q, t, ans)), None)


def quiz_bank():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from quiz_bank import QUIZ
    return QUIZ


QUIZ_ANSWER_DELAY = 3600        # ответ — всегда ровно через час после викторины
COMMENT_HELP = ("Чтобы я писал ответы в комментарии, добавьте меня в группу обсуждений канала администратором:\n"
                "группа с комментариями → название → Изменить → Администраторы → Добавить → @napominanie_shop_helper_bot. "
                "Хватит любых прав.")


def note_channel_forward(st, msg):
    """Пост канала, который Telegram сам переслал в группу обсуждений: ответ на него = комментарий под постом."""
    o = msg.get("forward_origin") or {}
    ch = o.get("chat") or msg.get("forward_from_chat") or {}
    mid = o.get("message_id") or msg.get("forward_from_message_id")
    if msg.get("is_automatic_forward") and mid and (ch.get("username") or "").lower() == MAIN_CHANNEL[1:].lower():
        d = st.setdefault("disc", {})
        d[str(mid)] = [msg["chat"]["id"], msg["message_id"]]
        for k in sorted(d, key=int)[:-60]:
            del d[k]
        if not st.get("disc_ok") and st.get("owner"):
            st["disc_ok"] = True
            safe(api, "sendMessage", chat_id=st["owner"],
                 text="✅ Вижу комментарии канала. Ответы на викторины буду писать туда через час.")


def send_answer(st, holder, text):
    """Ответ викторины — комментарием под ней. Не вышло — готовый ответ владельцу (в канал постом не выкладываем)."""
    mid = holder.get("mid")
    g = st.get("disc", {}).get(str(mid)) if mid else None
    err = "бот не видит группу с комментариями"
    if g:
        try:
            return api("sendMessage", chat_id=g[0], text=text, parse_mode="HTML", disable_web_page_preview=True,
                       reply_parameters={"message_id": g[1]})
        except TgError as e:
            err = str(e)[:150]
    link = f"https://t.me/{MAIN_CHANNEL[1:]}/{mid}" if mid else f"https://t.me/{MAIN_CHANNEL[1:]}"
    api("sendMessage", chat_id=st["owner"], disable_web_page_preview=True,
        text=f"⚠️ Не смог написать ответ в комментарии ({err}). Ответ ниже — вставьте его сами под викториной: {link}\n\n{COMMENT_HELP}")
    return api("sendMessage", chat_id=st["owner"], text=text, parse_mode="HTML", disable_web_page_preview=True)


def quiz_pick_time(day):
    import random
    y, mo, d = map(int, day.split("-"))
    lo = msk_ts(y, mo, d, *QUIZ_FROM)
    hi = msk_ts(y, mo, d, *QUIZ_TO)
    slots = [msk_ts(y, mo, d, h, mi) for h, mi, _ in MAIN_SLOTS]
    for _ in range(200):
        ts = random.randint(lo, hi) // 60 * 60
        fol = ts + QUIZ_ANSWER_DELAY
        if all(abs(ts - s) > 40 * 60 and abs(fol - s) > 25 * 60 for s in slots):
            return ts, fol
    return lo, lo + QUIZ_ANSWER_DELAY


def quiz_next(st, day=None):
    qs = st.setdefault("quiz", {})
    used = qs.setdefault("used", [])
    bank = quiz_bank()
    free = [i for i in range(len(bank)) if i not in used]
    for i in list(free):                    # похожие на уже выходившие — не публикуем
        if quiz_dup(st, bank[i][1], bank[i][2]):
            used.append(i)
            free.remove(i)
    if not free:
        qs["plan"] = None
        if not qs.get("empty_note"):
            qs["empty_note"] = True
            safe(api, "sendMessage", chat_id=st["owner"],
                 text="🧩 Новых викторин не осталось: все вопросы банка уже выходили или похожи на вышедшие. "
                      "Попросите Claude добавить новые вопросы.")
        return
    qs["empty_note"] = False
    q = free[0]
    day = day or qs.get("next_day") or QUIZ_START_DAY
    at, fol = quiz_pick_time(day)
    while at < time.time() + 600:       # день уже прошёл — переносим
        y, mo, dd = map(int, day.split("-"))
        day = time.strftime("%Y-%m-%d", time.gmtime(msk_ts(y, mo, dd, 12, 0) + MSK + 86400))
        at, fol = quiz_pick_time(day)
    qs["plan"] = {"day": day, "q": q, "at": at, "fol": fol}
    quiz_preview(st)


def quiz_preview(st):
    p = st["quiz"]["plan"]
    e, q, c, w, f = quiz_bank()[p["q"]]
    if p.get("ctrl"):
        safe(api, "deleteMessage", chat_id=st["owner"], message_id=p["ctrl"])
    txt = (f"🧩 <b>Следующая викторина — {msk_fmt(p['at'])}</b>\n\n{html.escape(e + ' ' + q)}\n"
           f"✅ {html.escape(c)}\n" + "".join(f"▫️ {html.escape(x)}\n" for x in w) + "▫️ Не знаю, но очень хочу узнать ответ\n\n"
           f"Через час в комментариях под викториной выйдет ответ с доводом:\n<blockquote expandable>{f}</blockquote>")
    kb = {"inline_keyboard": [[{"text": "🔄 Другой вопрос", "callback_data": "qz:swap"}, {"text": "🚀 Выложить сейчас", "callback_data": "qz:now"}],
                              [{"text": "⏭ Пропустить этот день", "callback_data": "qz:skip"}]]}
    p["ctrl"] = api("sendMessage", chat_id=st["owner"], text=txt[:4000], parse_mode="HTML", reply_markup=kb, disable_notification=True)["message_id"]


def quiz_vk(st, question, opts, fol):
    """Владельцу — та же викторина в виде, удобном для опроса в ВК (нажатие на текст копирует его)."""
    from html import escape, unescape
    lines = ["📘 <b>Викторина для ВК</b> — нажмите на текст, чтобы скопировать\n",
             "<b>Пост → Опрос.</b> Тема опроса:", f"<code>{escape(question)}</code>\n", "<b>Варианты:</b>"]
    lines += [f"<code>{escape(o)}</code>" for o in opts]
    lines += ["\n<b>Текст поста над опросом:</b>",
              "<code>✍️ Пишите в комментариях, почему так думаете! Ответ — через час 👇</code>",
              "\nВ настройках: ✅ анонимный, ⏱ ограничить время — 1 час."]
    api("sendMessage", chat_id=st["owner"], text="\n".join(lines), parse_mode="HTML")
    plain = re.sub(r"<br\s*/?>", "\n", fol)
    plain = unescape(re.sub(r"<[^>]+>", "", plain)).strip()
    api("sendMessage", chat_id=st["owner"], parse_mode="HTML",
        text="📗 <b>Пост с ответом для ВК</b> — выложите через час после опроса:\n\n<pre>" + escape(plain) + "</pre>")


def quiz_post(st):
    import random
    p = st["quiz"]["plan"]
    e, q, c, w, f = quiz_bank()[p["q"]]
    dup = quiz_dup(st, q, c)
    if dup:                                  # за это время в канале вышла похожая — берём другую
        st["quiz"]["used"].append(p["q"])
        safe(api, "sendMessage", chat_id=st["owner"],
             text=f"🧩 Пропустил викторину «{q}» — в канале уже была похожая: «{dup}». Беру другой вопрос.")
        day, at, fol = p["day"], p["at"], p["fol"]
        quiz_next(st, day)
        if st["quiz"].get("plan"):
            st["quiz"]["plan"]["at"], st["quiz"]["plan"]["fol"] = at, fol
            return quiz_post(st)
        return
    p = st["quiz"]["plan"]
    opts = w[:] + [c]
    random.shuffle(opts)
    opts.append("Не знаю, но очень хочу узнать ответ")
    p["mid"] = api("sendPoll", chat_id=MAIN_CHANNEL, question=f"{e} {q}", options=[{"text": o} for o in opts],
                   type="quiz", correct_option_id=opts.index(c), is_anonymous=True)["message_id"]
    p["posted"] = time.time()
    p["fol"] = p["posted"] + QUIZ_ANSWER_DELAY
    st["quiz"]["used"].append(p["q"])
    safe(quiz_vk, st, f"{e} {q}", opts, f)
    safe(api, "editMessageReplyMarkup", chat_id=st["owner"], message_id=p.get("ctrl"), reply_markup={"inline_keyboard": []})
    safe(api, "sendMessage", chat_id=st["owner"], text=f"🧩 Викторина опубликована. Ответ с доводом выйдет в комментариях {msk_fmt(p['fol'])}.", disable_notification=True)


def quiz_done(st):
    p = st["quiz"]["plan"]
    y, mo, d = map(int, p["day"].split("-"))
    st["quiz"]["next_day"] = time.strftime("%Y-%m-%d", time.gmtime(msk_ts(y, mo, d, 12, 0) + MSK + 2 * 86400))
    st["quiz"]["plan"] = None
    quiz_next(st)


def main_quiz_tick(st):
    qs = st.setdefault("quiz", {})
    if not qs.get("plan"):
        quiz_next(st)
        return
    p = qs["plan"]
    if not p.get("posted") and time.time() >= p["at"]:
        try:
            quiz_post(st)
        except TgError as e:
            safe(api, "sendMessage", chat_id=st["owner"], text=f"⚠️ Викторина не вышла: {str(e)[:150]}. Бот должен быть администратором @napominanie444.")
            p["at"] = time.time() + 1800
        return
    if p.get("posted") and not p.get("fol_done") and time.time() >= p["fol"]:
        f = quiz_bank()[p["q"]][4]
        send_answer(st, p, f)
        p["fol_done"] = True
        quiz_done(st)


def quiz_demo(st):
    """Прислать владельцу в личку ближайшую викторину ровно так, как она выйдет в канале."""
    import random
    qs = st.setdefault("quiz", {})
    if not qs.get("plan"):
        quiz_next(st)
    p = qs["plan"]
    e, q, c, w, f = quiz_bank()[p["q"]]
    opts = w[:] + [c]
    random.shuffle(opts)
    opts.append("Не знаю, но очень хочу узнать ответ")
    api("sendMessage", chat_id=st["owner"], text=f"👇 Так будет выглядеть викторина {msk_fmt(p['at'])} в @napominanie444 (это пример, в канал ничего не ушло):")
    api("sendPoll", chat_id=st["owner"], question=f"{e} {q}", options=[{"text": o} for o in opts],
        type="quiz", correct_option_id=opts.index(c), is_anonymous=True)
    api("sendMessage", chat_id=st["owner"], text=f, parse_mode="HTML", disable_web_page_preview=True)
    api("sendMessage", chat_id=st["owner"], text="☝️ А это ответ — он выйдет в комментариях под викториной ровно через час.")


def quiz_handle_cb(st, cq, act):
    ans = lambda t=None: safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text=t)
    p = st.get("quiz", {}).get("plan")
    if not p or p.get("posted"):
        return ans("Эта викторина уже вышла")
    if act == "swap":
        bank = quiz_bank()
        used = set(st["quiz"].get("used", []))
        free = [i for i in range(len(bank)) if i not in used and i != p["q"] and not quiz_dup(st, bank[i][1], bank[i][2])]
        if free:
            p["q"] = ([i for i in free if i > p["q"]] or free)[0]
        quiz_preview(st)
        return ans("Заменил вопрос")
    if act == "now":
        ans("Публикую…")
        quiz_post(st)
        return
    if act == "skip":
        st["quiz"]["plan"] = None
        st["quiz"]["next_day"] = time.strftime("%Y-%m-%d", time.gmtime(time.time() + MSK + 86400))
        quiz_next(st)
        return ans("Перенёс на следующий день")
    ans()


# ---------- Серия «Рамадан»: вступление + викторины; сразу после викторины — связанный пост, ответ — через час в комментариях ----------
RQ_ANSWER_DELAY = QUIZ_ANSWER_DELAY
RQ_IDK = "Не знаю, но очень хочу узнать ответ"


def rq_bank():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ramadan
    return ramadan


def rq_kb(i, it):
    if it["st"] != "new":
        return {"inline_keyboard": []}
    return {"inline_keyboard": [[{"text": "🚀 Выложить сейчас", "callback_data": f"rq:now:{i}"},
                                 {"text": "❌ Не надо", "callback_data": f"rq:no:{i}"}]]}


def rq_status(it):
    return {"new": "", "no": "\n\n❌ Не публикуем",
            "sched": f"\n\n📅 Выйдет {msk_fmt(it.get('at') or 0)}",
            "posted": "\n\n✅ Опубликовано" + ("" if it.get("ans_done") or not it.get("ans") else f", ответ выйдет {msk_fmt(it['ans'])}")}[it["st"]]


def rq_ctrl_text(i, it):
    rb = rq_bank()
    if i == 0:
        return "🌙 <b>Рамадан · вступительный пост</b> (выше — как он будет выглядеть)" + rq_status(it)
    e, q, c, w, story, ans = rb.QUIZ[i - 1]
    return (f"🧩 <b>Рамадан · викторина {i} из {len(rb.QUIZ)}</b>\nВыше: викторина и пост, который выйдет сразу после неё.\n\n"
            f"Через час в комментариях выйдет ответ:\n<blockquote expandable>{ans}</blockquote>" + rq_status(it))


def rq_refresh(st, i):
    it = st["rq"]["items"][str(i)]
    safe(api, "editMessageText", chat_id=st["owner"], message_id=it.get("ctrl"), text=rq_ctrl_text(i, it)[:4096],
         parse_mode="HTML", disable_web_page_preview=True, reply_markup=rq_kb(i, it))


def rq_poll(chat, i, silent=False):
    import random
    e, q, c, w, story, ans = rq_bank().QUIZ[i - 1]
    opts = w[:] + [c]
    random.shuffle(opts)
    opts.append(RQ_IDK)
    return api("sendPoll", chat_id=chat, question=f"{e} {q}", options=[{"text": o} for o in opts],
        type="quiz", correct_option_id=opts.index(c), is_anonymous=True, disable_notification=silent)["message_id"]


def rq_send_preview(st):
    rb = rq_bank()
    st["rq"] = {"items": {}}
    api("sendMessage", chat_id=st["owner"], parse_mode="HTML",
        text=f"🌙 <b>Серия «Рамадан» для @napominanie444</b>\n\nВступительный пост и {len(rb.QUIZ)} викторин. "
             "Сразу после каждой викторины выходит связанный пост (ответа в нём нет), а через час — ответ с доводом в комментариях.\n\n"
             "Ниже всё по порядку — так, как будет в канале. Под каждым — кнопки. "
             "В самом конце — кнопки «выложить всё сразу» или «по одной в день».")
    for i in range(len(rb.QUIZ) + 1):
        it = {"st": "new"}
        st["rq"]["items"][str(i)] = it
        if i == 0:
            first = api("sendMessage", chat_id=st["owner"], text=rb.INTRO, parse_mode="HTML", disable_notification=True)["message_id"]
        else:
            rq_poll(st["owner"], i, silent=True)
            first = api("sendMessage", chat_id=st["owner"], text=rb.QUIZ[i - 1][4], parse_mode="HTML",
                        disable_web_page_preview=True, disable_notification=True)["message_id"]
        it["ctrl"] = api("sendMessage", chat_id=st["owner"], text=rq_ctrl_text(i, it)[:4096], parse_mode="HTML",
                         disable_web_page_preview=True, reply_markup=rq_kb(i, it), disable_notification=True,
                         reply_parameters={"message_id": first, "allow_sending_without_reply": True})["message_id"]
        time.sleep(0.5)
    st["rq"]["all_ctrl"] = api("sendMessage", chat_id=st["owner"], parse_mode="HTML",
                               text="🌙 <b>Как выложить серию «Рамадан»?</b>\n\n"
                                    "🚀 <b>Всё сейчас</b> — вступление и все викторины подряд, ответы через час в комментариях.\n"
                                    "📅 <b>По одной в день</b> — с завтрашнего дня в 19:00 по Москве (вступление — сейчас), "
                                    "ответ каждый раз через час в комментариях.\n\nИли выкладывайте по одной кнопками выше.",
                               reply_markup={"inline_keyboard": [[{"text": "🚀 Всё сейчас", "callback_data": "rq:all:0"},
                                                                  {"text": "📅 По одной в день", "callback_data": "rq:daily:0"}]]})["message_id"]


def rq_publish(st, i):
    rb = rq_bank()
    it = st["rq"]["items"][str(i)]
    if i == 0:
        api("sendMessage", chat_id=MAIN_CHANNEL, text=rb.INTRO, parse_mode="HTML", disable_web_page_preview=True)
    else:
        q, c = rb.QUIZ[i - 1][1], rb.QUIZ[i - 1][2]
        dup = quiz_dup(st, q, c, skip_q=q)
        if dup:
            it["st"] = "no"
            rq_refresh(st, i)
            safe(api, "sendMessage", chat_id=st["owner"],
                 text=f"🧩 Рамадан, викторина {i}: не публикую — в канале уже была похожая «{dup}».")
            return
        it["mid"] = rq_poll(MAIN_CHANNEL, i)
        time.sleep(1)
        api("sendMessage", chat_id=MAIN_CHANNEL, text=rb.QUIZ[i - 1][4], parse_mode="HTML", disable_web_page_preview=True)
        it["ans"] = time.time() + RQ_ANSWER_DELAY
    it["st"] = "posted"
    rq_refresh(st, i)


def rq_tick(st):
    rq = st.get("rq")
    if not rq:
        return
    rb = rq_bank()
    for k in sorted(rq["items"], key=int):
        it, i = rq["items"][k], int(k)
        try:
            if it["st"] == "sched" and time.time() >= it.get("at", 0):
                rq_publish(st, i)
            if it["st"] == "posted" and it.get("ans") and not it.get("ans_done") and time.time() >= it["ans"]:
                send_answer(st, it, rb.QUIZ[i - 1][5])
                it["ans_done"] = True
                rq_refresh(st, i)
        except TgError as e:
            safe(api, "sendMessage", chat_id=st["owner"], text=f"⚠️ Рамадан, пункт {i}: не вышло ({str(e)[:150]}). Повторю позже.")
            if it["st"] == "sched":
                it["at"] = time.time() + 1800
            elif it.get("ans") and not it.get("ans_done"):
                it["ans"] = time.time() + 1800
            return


def rq_handle_cb(st, cq, act, i):
    ans = lambda t=None: safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text=t)
    rq = st.get("rq")
    if not rq:
        return ans("Серия не найдена")
    items = rq["items"]
    if act in ("all", "daily"):
        safe(api, "editMessageReplyMarkup", chat_id=st["owner"], message_id=rq.get("all_ctrl"), reply_markup={"inline_keyboard": []})
        new = [int(k) for k, it in items.items() if it["st"] == "new"]
        if not new:
            return ans("Уже всё запланировано")
        now = time.time()
        y, mo, d = map(int, time.strftime("%Y-%m-%d", time.gmtime(now + MSK)).split("-"))
        day = 0
        for n, k in enumerate(sorted(new)):
            it = items[str(k)]
            it["st"] = "sched"
            if act == "all" or k == 0:
                it["at"] = now + n * 120          # по очереди, раз в ~2 минуты (за один круг бота)
            else:
                day += 1
                it["at"] = msk_ts(y, mo, d, 19, 0) + day * 86400
            rq_refresh(st, k)
        ans("Готово")
        when = "начну публиковать прямо сейчас" if act == "all" else "вступление — сейчас, викторины — каждый день в 19:00"
        safe(api, "sendMessage", chat_id=st["owner"], text=f"🌙 Серия «Рамадан»: {when}. Ответы — в комментариях через час после каждой викторины.")
        rq_tick(st)
        return
    it = items.get(str(i))
    if not it or it["st"] != "new":
        return ans("Уже решено")
    if act == "no":
        it["st"] = "no"
        rq_refresh(st, i)
        return ans("Не публикую")
    if act == "now":
        ans("Публикую…")
        rq_publish(st, i)


HELP = ("Ассаляму алейкум! Я помогаю вести ваши каналы.\n\n"
        "🛍 <b>Магазин @napominanie_shop</b>\n"
        "• Сам слежу за каналами оптовиков и присылаю новые товары на проверку.\n"
        "• Перешлите мне пост из любого канала или пришлите фото с подписью — я оформлю его как товар.\n"
        "• Каждый день в 10:00 присылаю подборку товаров поставщиков, которых у вас ещё нет.\n"
        "/list — товары, ждущие решения\n/more — ещё подборку прямо сейчас\n/otzyv — выложить отзывы клиентов\n"
        "/sajt — отзывы на сайте\n/stat — статистика сайта\n"
        "/nalichie — закончившиеся товары (на сайте — «Предзаказ»). Отметить: «закончился 4330» / «есть 4330»\n\n"
        "📚 <b>Основной канал @napominanie444</b>\n"
        "/kanal — режим основного канала: всё, что пришлёте, пойдёт туда\n"
        "/magazin — вернуться к товарам магазина\n"
        "/ochered — очередь постов и ближайшая викторина\n"
        "/viktorina — показать следующую викторину мне в личку\n"
        "Видео всегда идут в основной канал. Расписание: 05:00 пост · 10:00 видео · 15:00 пост · 20:00 видео. "
        "Викторины — через день в случайное время.")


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


PROMO_TAIL = ("Доставка через Ozon, 7–10 дней.\n"
              "Каталог: napominanie-shop.ru\n\n"
              "Заказ: @timaev_e · WhatsApp +7 988 092-96-96")
PROMOS = {
    "dom": ("img/promo/dostavka",
            "Бесплатная доставка от 5 000 ₽\n"
            "Акция 3 дня — до понедельника, 4 января\n\n"
            "Рамадан уже через несколько недель, ин шаа Аллах. Время подготовить дом и подарки для близких заранее.\n\n"
            "Коврик плюшевый, 70×130 см — 3 000 ₽\n"
            "Бахурница люкс — 1 500 ₽\n"
            "Аромакомплект 3 в 1, подарочная коробка — 1 300 ₽\n"
            "Светильник «Рамадан» — 1 350 ₽\n"
            "Чаша на светильнике с луной — 1 650 ₽\n"
            "Лукумница с полумесяцем — 1 150 ₽\n\n" + PROMO_TAIL),
    "knigi": ("img/promo/knigi",
              "Книги с бесплатной доставкой от 5 000 ₽\n"
              "Акция 3 дня — до понедельника, 4 января\n\n"
              "Хорошая книга — лучший подарок себе и близким, особенно перед Рамаданом.\n\n"
              "Завет с Авраамом — 2 050 ₽\n"
              "Сподвижницы. Сотворившие историю, но забытые уммой — 1 350 ₽\n"
              "Мусульманин среди пиратов — 1 900 ₽\n"
              "Большая книга Рамадана — 1 450 ₽\n"
              "Тени Аль-Андалуса — 1 300 ₽\n"
              "Путь двух переселений — 2 200 ₽\n\n" + PROMO_TAIL.replace("Каталог:", "Все книги:")),
}


def promo_caption(text):
    first, _, rest = text.partition("\n")
    return f"<b>{html.escape(first)}</b>\n" + html.escape(rest)


def send_promo_pack(st):
    """Акция: альбомы владельцу с кнопкой «в оба канала», затем сторис файлами для скачивания."""
    owner = st["owner"]
    safe(api, "sendMessage", chat_id=owner,
         text="🛍 Акция «бесплатная доставка от 5 000 ₽» — всё готово 👇\n\n"
              "1) Два поста-альбома: под каждым кнопка «Опубликовать в оба канала» (магазин и @napominanie444).\n"
              "2) Ниже — сторис файлами: скачайте и выложите в сторис Telegram, ВК и статус WhatsApp.\n\n"
              "Прежние варианты поста акции, если приходили, отклоните.")
    st.setdefault("promo", {})
    for key, (folder, text) in PROMOS.items():
        cap = promo_caption(text)
        files, media = {}, []
        for k in range(1, 7):
            with open(os.path.join(ROOT, folder, f"{k}.jpg"), "rb") as fh:
                files[f"p{k}"] = fh.read()
            m = {"type": "photo", "media": f"attach://p{k}"}
            if k == 1:
                m.update(caption=cap, parse_mode="HTML")
            media.append(m)
        msgs = safe(api, "sendMediaGroup", files=files, chat_id=owner, media=media) or []
        ids = [m["photo"][-1]["file_id"] for m in msgs if m.get("photo")]
        if not ids:
            continue
        st["promo"][key] = {"ids": ids, "cap": cap}
        safe(api, "sendMessage", chat_id=owner, text="☝️ " + ("Товары для дома" if key == "dom" else "Книги"),
             reply_parameters={"message_id": msgs[0]["message_id"], "allow_sending_without_reply": True},
             reply_markup={"inline_keyboard": [[{"text": "🚀 Опубликовать в оба канала", "callback_data": f"pr:pub:{key}"},
                                                {"text": "❌ Не надо", "callback_data": f"pr:no:{key}"}]]})
    for folder, name in (("img/promo/dostavka", "Сторис — товары для дома"), ("img/promo/knigi", "Сторис — книги")):
        with open(os.path.join(ROOT, folder, "story.jpg"), "rb") as fh:
            data = fh.read()
        safe(api, "sendPhoto", files={"photo": data}, chat_id=owner, caption=name)
        safe(api, "sendDocument", files={"document": data}, chat_id=owner,
             caption=name + " — файл в полном качестве, для скачивания")


def promo_cb(st, cq):
    _, act, key = cq["data"].split(":", 2)
    msg = cq.get("message") or {}
    safe(api, "editMessageReplyMarkup", chat_id=st["owner"], message_id=msg.get("message_id"),
         reply_markup={"inline_keyboard": []})
    p = (st.get("promo") or {}).get(key)
    if act == "no" or not p:
        safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Хорошо, не публикую")
        return
    links = []
    for ch in (CHANNEL, MAIN_CHANNEL):
        media = [{"type": "photo", "media": fid} for fid in p["ids"]]
        media[0].update(caption=p["cap"], parse_mode="HTML")
        r = safe(api, "sendMediaGroup", chat_id=ch, media=media)
        links.append(f"✅ t.me/{ch.lstrip('@')}/{r[0]['message_id']}" if r else f"⚠️ {ch}: не получилось")
    safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Готово")
    safe(api, "sendMessage", chat_id=st["owner"], disable_web_page_preview=True,
         text="Опубликовано:\n" + "\n".join(links))

SET4 = [
    ("01_serdce.jpg", "Так много в сердце, а сказать не смог 🤍"),
    ("02_temnota.jpg", "<b>Можно ли совершать намаз в темноте?</b>\n\n"
                       "Шейха Ибн ʼУсаймина спросили о словах, будто молитва в темноте нежелательна. Он ответил: "
                       "«Я не знаю такого хадиса, и тот, кто его передаёт, должен это проверить. Во времена Пророка ﷺ "
                       "молились в основном именно в темноте, ведь в мечетях тогда не было светильников. "
                       "ʼАиша сказала: „В те времена в домах не было светильников“»\n\n"
                       "📚 аль-Бухари, 382; Муслим, 512; Ибн ʼУсаймин, «аль-Маджму'», 13/301"),
    ("03_zamena.jpg", "Когда ты оставляешь что-то ради Аллаха, Он даёт взамен лучшее — и по качеству, и по количеству. "
                      "Нужно лишь немного доверия и терпения 🤍\n\n"
                      "«Вот возвестил ваш Господь: если вы будете благодарны, Я дам вам ещё больше, "
                      "а если будете неблагодарны, то наказание Моё сурово»\n"
                      "Сура «Ибрахим», 14:7"),
    ("04_prednaznacheno.jpg", "То, что предназначено тебе, не обойдёт тебя стороной 🤍\n\n"
                              "«Знай, что то, что постигло тебя, не могло тебя миновать, "
                              "а то, что миновало тебя, не могло тебя постичь»\n"
                              "Абу Дауд, 4699"),
    ("05_kiyama.mp4", "«Нет! Вы любите жизнь ближнюю и пренебрегаете Последней жизнью. "
                      "Одни лица в тот день будут сиять и взирать на своего Господа. "
                      "Другие же лица в тот день будут омрачены…»\n\n"
                      "Сура «Аль-Кияма», 75:20–25"),
    ("06_ghashiya.mp4", "Сура «Аль-Гашия» («Покрывающее»), 88 🤍\n\n"
                        "«К Нам они вернутся, и затем Мы потребуем у них отчёта» (88:25–26)"),
]


def handle_callback(st, cq):
    if not is_owner(st, cq.get("from")):
        safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Нет доступа")
        return
    mm = re.match(r"^(mq|mn|mt|ms|mb|mu|me|mc|mo|mk|md):(\d+)(?::(\d+))?$", cq.get("data") or "")
    if mm:
        try:
            main_handle_cb(st, cq, mm.group(1), mm.group(2), mm.group(3))
        except Exception as e:  # noqa: BLE001
            safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Ошибка: " + str(e)[:150])
        return
    vm = re.match(r"^rv1:(pub|no)$", cq.get("data") or "")
    if vm:
        try:
            review_call_cb(st, cq, vm.group(1))
        except Exception as e:  # noqa: BLE001
            safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Ошибка: " + str(e)[:150])
        return
    rqm = re.match(r"^rq:(now|no|all|daily):(\d+)$", cq.get("data") or "")
    if rqm:
        try:
            rq_handle_cb(st, cq, rqm.group(1), int(rqm.group(2)))
        except Exception as e:  # noqa: BLE001
            safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Ошибка: " + str(e)[:150])
        return
    qm = re.match(r"^qz:(swap|now|skip)$", cq.get("data") or "")
    if qm:
        try:
            quiz_handle_cb(st, cq, qm.group(1))
        except Exception as e:  # noqa: BLE001
            safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Ошибка: " + str(e)[:150])
        return
    rm = re.match(r"^(rok|rdl|rrm):([\w-]+)$", cq.get("data") or "")
    if rm:
        try:
            handle_review_cb(st, cq, rm.group(1), rm.group(2))
        except Exception as e:  # noqa: BLE001
            safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Ошибка: " + str(e)[:150])
        return
    if (cq.get("data") or "").startswith("pr:"):
        promo_cb(st, cq)
        return
    if cq.get("data") in ("dc:pub", "dc:no"):   # ежедневная карточка (bot/daily/post.py)
        msg = cq.get("message") or {}
        safe(api, "editMessageReplyMarkup", chat_id=st["owner"], message_id=msg.get("message_id"),
             reply_markup={"inline_keyboard": []})
        if cq["data"] == "dc:no":
            safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Хорошо, не публикую")
            return
        r = safe(api, "copyMessage", chat_id=MAIN_CHANNEL, from_chat_id=st["owner"], message_id=msg.get("message_id"))
        if r and r.get("message_id"):
            if msg.get("caption"):      # тот же пост из плана второй раз не выкладываем
                st.setdefault("dc_caps", []).append(cap_key(html.escape(msg["caption"])))
                del st["dc_caps"][:-100]
            safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="✅ Опубликовано")
            safe(api, "sendMessage", chat_id=st["owner"], disable_web_page_preview=True,
                 reply_parameters={"message_id": msg.get("message_id"), "allow_sending_without_reply": True},
                 text=f"✅ Опубликовано: t.me/{MAIN_CHANNEL.lstrip('@')}/{r['message_id']}")
        else:
            safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="⚠️ Не получилось, попробуйте ещё раз")
            safe(api, "editMessageReplyMarkup", chat_id=st["owner"], message_id=msg.get("message_id"),
                 reply_markup={"inline_keyboard": [[{"text": "🚀 Опубликовать в канал", "callback_data": "dc:pub"},
                                                    {"text": "❌ Не надо", "callback_data": "dc:no"}]]})
        return
    if cq.get("data") == "vkfix":
        safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Исправляю цены в VK…")
        msg = cq.get("message") or {}
        if msg.get("message_id"):
            safe(api, "editMessageReplyMarkup", chat_id=st["owner"], message_id=msg["message_id"],
                 reply_markup={"inline_keyboard": []})
        apply_vk_fixes(st)
        return
    if (cq.get("data") or "").startswith("stk:"):
        stock_cb(st, cq)
        return
    parts = (cq.get("data") or "").split(":")
    d = st["drafts"].get(parts[1]) if len(parts) > 1 else None
    if not d or d["status"] != "new":
        safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Этот товар уже обработан")
        return
    act = parts[0]
    note = None
    if act == "pm" and d.get("items"):
        mk = None if parts[2] == "f" else int(parts[2])
        for it in d["items"]:
            it["price"] = item_price(it, mk)
        d["price"] = min(it["price"] for it in d["items"])
        refresh(st, d)
        note = "Цены по формуле" if mk is None else f"+{mk}% ко всем"
    elif act == "p":
        d["price"] = int(parts[2])
        refresh(st, d)
        note = f"Цена: {fmt(d['price'])}"
    elif act in ("ap", "at"):
        kind = "price" if act == "ap" else "text"
        q = ("Напишите цену числом, например 1450" if kind == "price" else
             "Пришлите новый текст поста (без цены — её я добавлю сам)")
        if kind == "price" and d.get("items"):
            q = (f"Напишите {len(d['items'])} цен по порядку через пробел, например: "
                 + " ".join(str(it["price"]) for it in d["items"]))
        m = api("sendMessage", chat_id=st["owner"], text=f"Товар №{d['id']}: {q}",
                reply_markup={"force_reply": True, "input_field_placeholder": "1450" if kind == "price" else "Текст"},
                reply_parameters={"message_id": d["ctrl"], "allow_sending_without_reply": True})
        st["await"][str(m["message_id"])] = [d["id"], kind]
    elif act == "pub":
        if not d.get("price") and d.get("kind") != "review":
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
        note_channel_forward(st, msg)
        return
    if not is_owner(st, user):
        safe(api, "sendMessage", chat_id=msg["chat"]["id"],
             text=f"Это служебный бот магазина Napominanie Shop.\nКаталог товаров: {SITE}")
        return
    text = msg.get("text") or msg.get("caption") or ""
    reply = msg.get("reply_to_message")

    # ответ по основному каналу (новый текст / время)
    if reply:
        tgt = st["await"].get(str(reply["message_id"]))
        md_ = st.get("mp", {}).get(tgt[0]) if tgt and tgt[1] in ("mtext", "mtime") else None
        if not md_:
            md_ = next((x for x in st.get("mp", {}).values()
                        if x.get("ctrl") == reply["message_id"] and x["status"] in ("new", "queued")), None)
            tgt = [None, "mtext"] if md_ else tgt
        if md_:
            st["await"].pop(str(reply["message_id"]), None)
            main_on_reply(st, md_, tgt[1], msg)
            return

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
            mo = re.match(r"^\s*(опт|закуп\w*)\s*:?\s*(\d[\d\s]*)", text, re.I)
            if mo:
                d["cost"] = int(re.sub(r"\D", "", mo.group(2)))
                d["sug"], d["why"] = suggest_for(d)
                d["price"] = d["sug"]
                refresh(st, d)
                safe(api, "sendMessage", chat_id=st["owner"], disable_notification=True,
                     text=f"Закупка {fmt(d['cost'])} — предлагаю {fmt(d['price'])} 👆")
                return
            nums = [int(x) for x in re.findall(r"\d+", re.sub(r"(?<=\d)[ .](?=\d{3}\b)", "", text))]
            if d.get("items") and kind != "text" and nums and not re.search(r"[A-Za-zА-Яа-яЁё]{3,}", text):
                if len(nums) != len(d["items"]):
                    safe(api, "sendMessage", chat_id=st["owner"],
                         text=f"Нужно {len(d['items'])} цен по порядку, а я вижу {len(nums)}. Пришлите ещё раз.")
                    return
                for it, v in zip(d["items"], nums):
                    it["price"] = v
                d["price"] = min(nums)
                refresh(st, d)
                safe(api, "sendMessage", chat_id=st["owner"], text=f"Готово, цены товара №{d['id']} обновлены 👆",
                     disable_notification=True)
                return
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

    if text.startswith("/nalichie") or text.lower().strip() in ("наличие", "/наличие"):
        stock_list(st)
        return
    if (text and not main_mode(st) and not msg.get("forward_origin") and not msg_media(msg)
            and stock_text(st, text)):
        return
    if text.startswith("/kanal"):
        st["main_mode"] = True
        safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML", text=(
            "📚 <b>Режим основного канала включён</b> (@napominanie444)\n\n"
            "Присылайте или пересылайте сюда посты, фото, альбомы и видео — я уберу рекламу чужих каналов, "
            "покажу, как это будет выглядеть, и поставлю в очередь:\n"
            "05:00 пост · 10:00 видео · 15:00 пост · 20:00 видео\n\n"
            "Вернуться к товарам магазина — /magazin\nОчередь — /ochered"))
        return
    if text.startswith("/magazin"):
        st["main_mode"] = False
        safe(api, "sendMessage", chat_id=st["owner"],
             text="🛍 Режим магазина: принимаю товары для @napominanie_shop. Основной канал — /kanal")
        return
    if text.startswith("/viktorina") or text.lower().strip() == "викторина":
        safe(quiz_demo, st)
        return
    if text.startswith("/ochered") or text.startswith("/queue"):
        safe(main_queue_list, st)
        return
    if (main_mode(st) or msg.get("video") or msg.get("animation")) and not text.startswith("/"):
        if safe(main_on_message, st, msg):
            return

    is_rev = review_mode(st) or bool(re.match(r"^\s*отзыв", text, re.I))
    if msg.get("photo"):
        photo = {"file_id": msg["photo"][-1]["file_id"]}
        gid = msg.get("media_group_id")
        if gid:
            a = st["albums"].setdefault(gid, {"photos": [], "text": "", "src": None, "t": 0})
            a["photos"].append(photo)
            a["text"] = a["text"] or text
            a["src"] = a["src"] or fwd_src(msg)
            a["review"] = a.get("review") or is_rev
            a["t"] = time.time()
        elif is_rev:
            review_draft(st, [photo])
        else:
            draft_from_forward(st, text, [photo], fwd_src(msg))
        return

    if text.startswith("/otzyv") or text.lower().strip() in ("отзывы", "/otzivy"):
        st["rev_until"] = time.time() + REVIEW_MINUTES * 60
        safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML", text=(
            "⭐ <b>Режим отзывов включён</b> (на 30 минут).\n\n"
            "Присылайте сюда:\n"
            "• <b>скриншоты</b> переписок с отзывами (обрежьте имя и аватарку клиента);\n"
            "• <b>пересланные сообщения</b> клиентов с текстом — я сделаю из них красивую карточку, "
            "имя туда не попадёт;\n"
            "• <b>фото</b>, которые прислали клиенты.\n\n"
            "По каждому пришлю превью с кнопкой «Опубликовать отзыв». Закончить — /gotovo"))
        return
    if text.startswith("/stat") or text.lower().strip() in ("статистика", "/статистика"):
        try:
            site_stats(st)
        except Exception as e:  # noqa: BLE001
            print("  ! stat:", e, file=sys.stderr)
            safe(api, "sendMessage", chat_id=st["owner"], text=f"Не получилось собрать статистику: {str(e)[:150]}")
        return
    if text.startswith("/sajt") or text.startswith("/site"):
        safe(list_site_reviews, st)
        return
    if text.startswith("/gotovo"):
        st.pop("rev_until", None)
        safe(api, "sendMessage", chat_id=st["owner"], text="Режим отзывов выключен. Снова присылаю товары как обычно 👍")
        return
    if review_mode(st) and text and not text.startswith("/"):
        safe(review_from_text, st, text)
        return

    if text.startswith("/more"):
        safe(api, "sendMessage", chat_id=st["owner"], text="Ищу товары, которых у вас нет… 🔎")
        n = daily_digest(st, force=True)
        if not n:
            safe(api, "sendMessage", chat_id=st["owner"], text="Новых товаров за месяц не нашёл — всё уже есть у вас или вы их пропустили 👍")
        return
    if text.startswith("/sverka") or text.startswith("/check"):
        safe(price_check, st)
        return
    if text.startswith("/vkfoto"):
        safe(api, "sendMessage", chat_id=st["owner"], text=vk_photo_test(), parse_mode="HTML")
        return
    if text.startswith("/vk"):
        safe(api, "sendMessage", chat_id=st["owner"], text=vk_check(), parse_mode="HTML", disable_web_page_preview=True)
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
    safe(api, "sendMessage", chat_id=st["owner"], text=HELP, parse_mode="HTML")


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
            if a.get("review"):
                review_draft(st, a["photos"])
            else:
                draft_from_forward(st, a["text"], a["photos"], a["src"])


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
        safe(main_flush, st)
        if time.time() - st.get("_rev_check", 0) > 60:
            st["_rev_check"] = time.time()
            safe(check_site_reviews, st)
            safe(views_snapshot, st)
            safe(promo_tick, st)
            safe(main_tick, st)
        save_state(st)
    flush_albums(st, force=True)
    safe(main_flush, st, True)


# ---------- каналы поставщиков ----------
DUPS = []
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
        sent = 0
        for p in new[-10:]:
            hs = []
            for u in p["imgs"][:2]:
                data = safe(fetch, u, True)
                if data:
                    IMG_CACHE[u] = data
                    h = dhash(data)
                    if h is not None:
                        hs.append(h)
            dup = find_dup(st, hs, "")
            if dup:
                DUPS.append((dup, f"{p['chan']}/{p['id']}"))
                mark_done(st, f"{p['chan']}/{p['id']}")
                continue
            safe(new_draft, st, p["text"], [{"url": u} for u in p["imgs"]], f"{p['chan']}/{p['id']}", hs)
            IMG_CACHE.clear()
            sent += 1
            save_state(st)
        print(f"  {name}: новых товаров {len(new)}, отправлено {sent}")
    if DUPS:
        lines = []
        for (reason, title, link), src in DUPS[:15]:
            t = html.escape(title or "товар")
            t = f'<a href="{link}">{t}</a>' if link else t
            lines.append(f"• {t} — {reason} (<a href=\"https://t.me/{src}\">у поставщика</a>)")
        safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML", disable_web_page_preview=True,
             disable_notification=True, text="🔁 Не стал присылать повторы:\n" + "\n".join(lines))
        DUPS.clear()


def mark_done(st, src):
    if src not in st["done_src"]:
        st["done_src"].append(src)
        del st["done_src"][:-5000]


def _uc():
    """Функции разбора из скрипта каталога (категории, названия)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("uc", os.path.join(ROOT, "scripts", "update_catalog.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def category_weights():
    """Какие категории у вас популярнее: по просмотрам на сайте, иначе по числу товаров."""
    try:
        src = open(os.path.join(ROOT, "products.js"), encoding="utf-8").read()
        prods = json.loads(re.search(r"window\.PRODUCTS\s*=\s*(\[.*\]);", src, re.S).group(1))
    except Exception:  # noqa: BLE001
        return {}
    cat = {str(p["id"]): p.get("c", "other") for p in prods}
    w = {}
    for c in cat.values():
        w[c] = w.get(c, 0) + 1
    try:
        idx = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
        db = re.search(r'firebase:\s*"([^"]+)"', idx).group(1).rstrip("/")
        views = json.loads(fetch(db + "/views.json") or "null") or {}
        for pid, n in views.items():
            if pid in cat and isinstance(n, int):
                w[cat[pid]] = w.get(cat[pid], 0) + n * 3
    except Exception as e:  # noqa: BLE001
        print("  ! просмотры:", e, file=sys.stderr)
    top = max(w.values() or [1])
    return {c: v / top for c, v in w.items()}


def ramadan_soon(today):
    import datetime as dt
    for r in RAMADAN:
        days = (dt.date.fromisoformat(r) - today).days
        if -30 <= days <= 75:
            return True
    return False


def daily_digest(st, force=False):
    """Раз в день — подборка товаров за месяц, которых нет в канале. Возвращает число отправленных."""
    import datetime as dt
    if not st["owner"]:
        return 0
    now = dt.datetime.utcnow() + dt.timedelta(hours=3)
    today = now.date().isoformat()
    if not force and (now.hour < DIGEST_HOUR or st.get("digest_day") == today):
        return 0
    st["digest_day"] = today
    cutoff = (now.date() - dt.timedelta(days=DIGEST_DAYS)).isoformat()
    uc = _uc()
    done = set(st["done_src"]) | {d.get("src") for d in st["drafts"].values()}
    cands = []
    for name in SOURCES:
        before = None
        for _ in range(15):
            try:
                posts = parse_channel(name, before)
            except Exception as e:  # noqa: BLE001
                print(f"  ! {name}: {e}", file=sys.stderr)
                break
            if not posts:
                break
            for p in posts:
                src = f"{p['chan']}/{p['id']}"
                if p["date"] < cutoff or src in done or not p["imgs"] or not any(find_prices(p["text"])):
                    continue
                low = p["text"].lower()
                if any(w in low for w in uc.EXCLUDE_WORDS):
                    continue
                p["src"] = src
                cands.append(p)
            before = min(x["id"] for x in posts)
            if min(x["date"] for x in posts if x["date"]) < cutoff:
                break
            time.sleep(0.7)
    if not cands:
        save_state(st)
        return 0
    weights = category_weights()
    boost = ramadan_soon(now.date())
    for p in cands:
        title = uc.make_title(p["text"]) or ""
        p["cat"] = uc.category(title, p["text"])
        age = (now.date() - dt.date.fromisoformat(p["date"])).days if p["date"] else DIGEST_DAYS
        p["score"] = weights.get(p["cat"], 0.2) * 2 + (1 - age / DIGEST_DAYS) + (1.5 if boost and p["cat"] == "ramadan" else 0)
    cands.sort(key=lambda p: -p["score"])
    sent = 0
    header = False
    for p in cands:
        if sent >= DIGEST_PER_DAY:
            break
        hs = []
        for u in p["imgs"][:2]:
            data = safe(fetch, u, True)
            if data:
                IMG_CACHE[u] = data
                h = dhash(data)
                if h is not None:
                    hs.append(h)
        if find_dup(st, hs, ""):
            mark_done(st, p["src"])
            IMG_CACHE.clear()
            continue
        if not header:
            left = len(cands)
            safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML",
                 text=f"📦 <b>Подборка дня</b> — товары поставщиков за последний месяц, которых нет в вашем канале.\n"
                      f"Сначала — из категорий, которые у вас лучше смотрят"
                      f"{' и к Рамадану' if boost else ''}. Ещё — командой /more.")
            header = True
        if safe(new_draft, st, p["text"], [{"url": u} for u in p["imgs"]], p["src"], hs):
            sent += 1
        IMG_CACHE.clear()
        save_state(st)
    save_state(st)
    print(f"  подборка: кандидатов {len(cands)}, отправлено {sent}")
    return sent


def trigger_site_update():
    tok, repo = os.environ.get("GH_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not tok or not repo:
        return
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/actions/workflows/update-catalog.yml/dispatches",
        data=json.dumps({"ref": "main"}).encode(), method="POST",
        headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"})
    safe(urllib.request.urlopen, req, timeout=30)


# ---------- наличие: «закончился» (на сайте — предзаказ) ----------
# слова — только с «закончился/появился»; короткие «нет/есть» — только с номером поста
STOCK_OUT = re.compile(r"^\s*(?:(?:закончил\w*|нет в наличии)\s+(.{2,60})|(?:/net|/нет|нет)\s+(\d{3,6}(?:[\s,]+\d{3,6})*))\s*$",
                       re.I | re.S)
STOCK_IN = re.compile(r"^\s*(?:(?:снова в наличии|появил\w*)\s+(.{2,60})|(?:/est|/есть|есть|в наличии)\s+(\d{3,6}(?:[\s,]+\d{3,6})*))\s*$",
                      re.I | re.S)


def site_products():
    try:
        src = open(os.path.join(ROOT, "products.js"), encoding="utf-8").read()
        return json.loads(re.search(r"window\.PRODUCTS\s*=\s*(\[.*\]);", src, re.S).group(1))
    except Exception as ex:  # noqa: BLE001
        print("  ! products.js:", ex, file=sys.stderr)
        return []


def stock_find(q):
    """Товары сайта по номерам постов или по словам из названия."""
    prods = site_products()
    ids = [int(x) for x in re.findall(r"\d{3,6}", q)]
    if ids:
        return [p for p in prods if p["id"] in ids]
    words = [w for w in re.findall(r"[а-яёa-z]{3,}", q.lower())]
    stem = lambda w: w[:max(4, len(w) - 2)]
    return [p for p in prods if words and all(stem(w) in p["t"].lower() for w in words)]


def stock_state(st, pid):
    """1 — закончился, 0 — в наличии (с учётом отметок, которые ещё не дошли до сайта)."""
    v = st.get("stock_pend", {}).get(str(pid))
    if v is not None:
        return v
    p = next((x for x in site_products() if x["id"] == pid), None)
    return 1 if p and p.get("o") else 0


def stock_set(st, ids, out):
    tok, repo = os.environ.get("GH_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not tok or not repo:
        return False
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/actions/workflows/set-stock.yml/dispatches",
        data=json.dumps({"ref": "main", "inputs": {"mode": "out" if out else "in",
                                                   "ids": " ".join(map(str, ids))}}).encode(), method="POST",
        headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"})
    if safe(urllib.request.urlopen, req, timeout=30) is None:
        return False
    pend = st.setdefault("stock_pend", {})
    for i in ids:
        pend[str(i)] = 1 if out else 0
    return True


def stock_done(st, ids, out):
    e = html.escape
    prods = {p["id"]: p for p in site_products()}
    names = "\n".join(f"• {e(prods[i]['t'])} (№{i})" for i in ids if i in prods)
    if not stock_set(st, ids, out):
        return f"Не получилось отметить — попробуйте ещё раз чуть позже.\n{names}"
    if out:
        return (f"🔔 <b>Отметил «Закончился»</b>:\n{names}\n\nНа сайте через 2–3 минуты вместо «Заказать» будет "
                "кнопка «Предзаказ». Покупатели напишут вам в Telegram/WhatsApp — запишите их и сообщите первыми, "
                "когда товар придёт.\nКогда появится — напишите «есть» и номер, например <code>есть "
                f"{ids[0]}</code>")
    return (f"✅ <b>Снова в наличии</b>:\n{names}\n\nНа сайте вернётся кнопка «Заказать» через 2–3 минуты.\n"
            "Не забудьте написать тем, кто оформил предзаказ 🙂")


def stock_list(st):
    e = html.escape
    site = {p["id"]: 1 if p.get("o") else 0 for p in site_products()}
    pend = st.setdefault("stock_pend", {})
    for k in [k for k, v in pend.items() if site.get(int(k)) == v]:
        del pend[k]                    # сайт уже обновился
    outs = [p for p in site_products() if stock_state(st, p["id"])]
    outs += [p for p in site_products() if not p.get("o") and st.get("stock_pend", {}).get(str(p["id"])) == 1
             and p not in outs]
    head = ("📦 <b>Наличие товаров</b>\n\n"
            "Закончился товар — напишите <code>закончился</code> и номер поста или слова из названия, например "
            "<code>закончился пропись</code>. На сайте у него появится кнопка «Предзаказ».\n"
            "Пришёл — напишите <code>есть</code> и номер или нажмите кнопку ниже.\n\n")
    if not outs:
        return safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML",
                    text=head + "Сейчас все товары в наличии.")
    kb = [[{"text": f"✅ Есть: {p['t'][:40]}", "callback_data": f"stk:i:{p['id']}"}] for p in outs[:20]]
    safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML",
         text=head + "<b>Закончились (на сайте — предзаказ):</b>\n" +
              "\n".join(f"• {e(p['t'])} (№{p['id']})" for p in outs),
         reply_markup={"inline_keyboard": kb})


def stock_text(st, text):
    """«закончился …» / «есть …». True — сообщение обработано."""
    m_out, m_in = STOCK_OUT.match(text), STOCK_IN.match(text)
    m = m_out or m_in
    if not m:
        return False
    out = bool(m_out)
    q = m.group(1) or m.group(2)
    found = stock_find(q)
    if not found:
        safe(api, "sendMessage", chat_id=st["owner"], text=(
            "Не нашёл такой товар на сайте. Напишите номер поста (он в конце ссылки на пост, "
            "например t.me/napominanie_shop/4330 → 4330) или другие слова из названия."))
        return True
    if len(found) == 1 or re.search(r"\d{3,6}", q):
        safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML",
             text=stock_done(st, [p["id"] for p in found], out))
        return True
    e = html.escape
    kb = [[{"text": ("🔔 Закончился: " if out else "✅ Есть: ") + p["t"][:40],
            "callback_data": f"stk:{'o' if out else 'i'}:{p['id']}"}] for p in found[:15]]
    safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML",
         text=f"Нашёл несколько товаров ({len(found)}). Какой отметить?", reply_markup={"inline_keyboard": kb})
    return True


def stock_cb(st, cq):
    _, act, pid = (cq.get("data") or "::").split(":")[:3]
    out = act == "o"
    msg = cq.get("message") or {}
    text = stock_done(st, [int(pid)], out)
    safe(api, "answerCallbackQuery", callback_query_id=cq["id"], text="Готово" if "Не получилось" not in text else "Ошибка")
    safe(api, "sendMessage", chat_id=st["owner"], parse_mode="HTML", text=text,
         reply_parameters={"message_id": msg["message_id"], "allow_sending_without_reply": True}
         if msg.get("message_id") else None)


FIX_4773 = [("Почему нас постигают испытания?", 770), ("Детям о Рамадане", 680),
            ("Детям о Пророке Мухаммаде ﷺ", 830), ("12 прав, которые мы должны соблюдать", 600),
            ("Детям о достоинстве приобретения знаний", 770), ("Детям и взрослым о мольбе", 770),
            ("Как воспитать праведных детей?", 850), ("Детям о книге их Господа", 600),
            ("Надёжная защита мусульманина", 770), ("А что будет после смерти?", 770)]
OPT_FIX = [  # посты, где покупателям была видна оптовая цена
    (4692, "Марс Эйдолон\nСтраниц: 368", 1900),
    (4672, "Арабские прописи\nРазмер 59×84", 400),
]


def upgrade_drafts(st):
    """Черновики из прошлых версий бота: пересчитать рекомендуемую цену и прибыль."""
    if not st["owner"]:
        return
    for d in st["drafts"].values():
        if d["status"] != "new" or d.get("v") == 2:
            continue
        old = d.get("sug") or d.get("retail") or (round_price(d["opt"] * 1.3) if d.get("opt") else None)
        d["sug"], d["why"] = suggest_for(d)
        if d.get("price") in (old, None):
            d["price"] = d["sug"]
        d["v"] = 2
        d.setdefault("h", [])
        d["sim"] = [{"title": p["title"], "price": p["price"]} for p in similar_titles(first_line(d["text"]))]
        refresh(st, d)
    save_state(st)

BOT_COMMANDS = [
    ("kanal", "📚 Основной канал: присылать посты и видео"),
    ("ochered", "🗓 Очередь основного канала"),
    ("viktorina", "🧩 Показать следующую викторину"),
    ("magazin", "🛍 Режим магазина (товары)"),
    ("list", "📦 Товары, ждущие решения"),
    ("more", "🔎 Подборка товаров поставщиков"),
    ("nalichie", "📦 Закончилось / снова в наличии"),
    ("stat", "📊 Статистика сайта"),
    ("otzyv", "⭐ Выложить отзывы в канал"),
    ("sajt", "💬 Отзывы на сайте"),
    ("help", "❔ Что умеет бот"),
]
BOT_COMMANDS_V = 2


def set_commands(st):
    """Меню команд (кнопка слева от поля ввода). Обновляем, когда меняется список."""
    if not st.get("owner") or st.get("cmds_v") == BOT_COMMANDS_V:
        return
    cmds = [{"command": c, "description": d} for c, d in BOT_COMMANDS]
    api("setMyCommands", commands=cmds, scope={"type": "chat", "chat_id": st["owner"]})
    api("setChatMenuButton", chat_id=st["owner"], menu_button={"type": "commands"})
    st["cmds_v"] = BOT_COMMANDS_V



def main():
    if not TOKEN:
        print("BOT_TOKEN не задан — бот пропускает запуск. Добавьте секрет BOT_TOKEN в настройках репозитория.")
        return
    st = load_state()
    st.pop("publish_happened", None)
    st.pop("_rev_check", None)
    me = api("getMe")
    print(f"Бот @{me['username']}")
    upgrade_drafts(st)
    safe(set_commands, st)
    poll(st, 1)                 # сначала разобрать накопившиеся нажатия
    check_sources(st)
    if not st.get("vk_seed1"):   # посты 09.12, которые не ушли в VK из-за ошибки с фото
        st["vk_seed1"] = True
        for did, d in st["drafts"].items():
            if d.get("status") == "published" and (d.get("post") or 0) >= 4517 and not d.get("vk"):
                st.setdefault("vk_queue", {})[did] = 1
    if not st.get("vk_seed2"):   # после исправления фото — дать очереди новые попытки
        st["vk_seed2"] = True
        for did, d in st["drafts"].items():
            if d.get("status") == "published" and (d.get("post") or 0) >= 4517 and not d.get("vk"):
                st.setdefault("vk_queue", {})[did] = 1
    safe(vk_retry, st)
    daily_digest(st)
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
