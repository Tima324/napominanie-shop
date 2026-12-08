#!/usr/bin/env python3
"""Добавляет на сайт новые товары из Telegram-канала.

Читает публичную ленту https://t.me/s/<канал>, находит посты новее последнего
товара в products.js, у которых есть цена и фото, скачивает фото (до 4 штук,
сжимает в WebP) и дописывает товары в products.js.

Запуск:  python scripts/update_catalog.py
         python scripts/update_catalog.py --since 4480   # взять посты новее 4480
"""
import argparse
import html
import io
import json
import os
import re
import sys
import time
import urllib.request

from PIL import Image

CHANNEL = "napominanie_shop"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "products.js")
IMG_DIR = os.path.join(ROOT, "img", "p")
MAX_PHOTOS = 4
MAX_PAGES = 15  # не глубже ~300 постов за один запуск
UA = "Mozilla/5.0 (compatible; catalog-updater)"

HEADER = (
    "// Каталог товаров. Собран из канала t.me/napominanie_shop\n"
    "// Поля: id — номер поста, t — название, d — описание, p — цена (руб.), "
    "m — несколько цен (\"от\"), c — категория, i — фото\n"
    "// Новые товары добавляет scripts/update_catalog.py. Правьте вручную, если нужно.\n"
)

# Слова, по которым пост не попадает на сайт (копии брендов и т.п.)
EXCLUDE_WORDS = ["louis vuitton", "гермес", "hermes", "airpods", "iphone", "pro max",
                 "lola rose", "beautylak", "chanel", "dior", "gucci", "rolex", "cartier"]

# Категории: первая подходящая по ключевым словам. Порядок важен.
CATS = [
    ("kids", ["для детей", "детям", "детская", "игрушк", "развивающая игра", "малыш", "прописи", "сказки"]),
    ("watches", ["часы"]),
    ("aroma", ["бахурниц", "парфюм", "аромат", "арома", "lattafa", "диффузор", "косметичк", "уход за"]),
    ("pack", ["пакет", "коробк", "сумка-коробка", "упаковк"]),
    ("namaz", ["коврик", "сундук", "подставка под коран", "чехол для корана", "четк", "чётк",
               "тюбетейк", "арафатк", "будильник", "подарочный набор", "набор подарочный", "кораны", "коран с"]),
    ("dishes", ["посуда", "поднос", "фруктовниц", "конфетниц", "кофенабор", "армуды", "салфет",
                "чайн", "термокружк", "ваза", "сахарниц", "горка", "сервиз", "тарелк", "кружк", "стакан"]),
    ("ramadan", ["светильник", "декор", "гирлянд", "луна", "звезд", "мечеть", "календар", "топпер",
                 "шары", "свеча", "роза", "картина", "хлопушк", "лампа", "торшер", "eid", "рамадан",
                 "минарет", "подсвечник", "ид "]),
    ("stationery", ["блокнот", "тетрад", "ежедневник", "ручк"]),
]
BOOK_HINTS = ["стр ", "стр.", "страниц", "книг", "автор", "тафсир", "хадис", "жизнеописан", "издани", "том"]

EMOJI = re.compile(r"[\U0001F000-\U0001FFFF☀-➿️‍]+")
PRICE = re.compile(
    r"(\d{1,3}(?:[ ., ]\d{3})+|\d{2,6})\s*(?:₽|р\b|р\.|руб)"
    r"|цена\s*:?\s*(\d{1,3}(?:[ ., ]\d{3})+|\d{2,6})", re.I)


def fetch(url, binary=False):
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            return data if binary else data.decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            if attempt == 2:
                raise
            print(f"  повтор {url}: {e}", file=sys.stderr)
            time.sleep(3)


def load_data():
    src = open(DATA, encoding="utf-8").read()
    cats = json.loads(re.search(r"window\.CATEGORIES\s*=\s*(\{.*?\});", src, re.S).group(1))
    prods = json.loads(re.search(r"window\.PRODUCTS\s*=\s*(\[.*\]);", src, re.S).group(1))
    return cats, prods


def save_data(cats, prods):
    body = json.dumps(prods, ensure_ascii=False, separators=(",", ":"))
    body = body.replace("},{", "},\n{")
    with open(DATA, "w", encoding="utf-8") as f:
        f.write(HEADER)
        f.write("window.CATEGORIES = " + json.dumps(cats, ensure_ascii=False) + ";\n")
        f.write("window.PRODUCTS = " + body + ";\n")


def parse_page(page):
    """Возвращает список постов страницы: {id, text, imgs, date}."""
    posts = []
    for chunk in re.split(r'<div class="tgme_widget_message_wrap', page)[1:]:
        m = re.search(r'data-post="%s/(\d+)"' % re.escape(CHANNEL), chunk, re.I)
        if not m:
            continue
        txt = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', chunk, re.S)
        text = ""
        if txt:
            text = re.sub(r"<br\s*/?>", "\n", txt.group(1))
            text = html.unescape(re.sub(r"<[^>]+>", "", text)).strip()
        imgs = re.findall(r"tgme_widget_message_photo_wrap[^>]*background-image:url\('([^']+)'\)", chunk)
        date = re.search(r'datetime="([^"]+)"', chunk)
        posts.append({"id": int(m.group(1)), "text": text, "imgs": imgs,
                      "date": date.group(1)[:10] if date else ""})
    return posts


def prices(text):
    out = []
    for m in PRICE.finditer(text):
        v = int(re.sub(r"\D", "", m.group(1) or m.group(2)))
        if 30 <= v <= 300000:
            out.append(v)
    return out


def clean(s):
    s = EMOJI.sub("", s)
    s = re.sub(r"\s+", " ", s).strip(" .…-–•:!\t")
    return s


def make_title(text):
    lines = [clean(l) for l in text.split("\n")]
    lines = [l for l in lines if l]
    skip = re.compile(r"^(новинка|новинки|новое поступление|снова в наличии|в наличии|у нас новинка|наш новый)\b", re.I)
    for l in lines:
        if skip.match(l) and len(l) < 25:
            continue
        l = re.sub(r"^(новинка|новое поступление|снова в наличии)[.!:,]*\s+", "", l, flags=re.I)
        if re.match(r"^(цена|размер|количество|артикул|длина|объ[её]м|высота|стр)\b", l, re.I):
            return None  # название не нашли до характеристик
        l = re.sub(r"\s*[-–]\s*\d[\d .]*\s*(₽|р\.?)\s*$", "", l).strip()
        if len(re.sub(r"[^A-Za-zА-Яа-яЁё]", "", l)) < 3:
            continue
        if l.isupper():
            l = l[0] + l[1:].lower()
        if len(l) > 70:
            l = l[:68].rsplit(" ", 1)[0] + "…"
        return l
    return None


def category(title, text):
    t = (title + "\n" + text).lower()
    for part in (title.lower(), t):  # сначала по названию, потом по всему тексту
        for cid, words in CATS:
            if any(w in part for w in words):
                return cid
    if any(w in t for w in BOOK_HINTS):
        return "books"
    return "books" if re.search(r"\bстр\b", t) else "other"


def save_photos(pid, urls):
    os.makedirs(IMG_DIR, exist_ok=True)
    paths = []
    for n, url in enumerate(urls[:MAX_PHOTOS]):
        rel = f"img/p/{pid}-{n}.webp"
        try:
            im = Image.open(io.BytesIO(fetch(url, binary=True))).convert("RGB")
        except Exception as e:  # noqa: BLE001
            print(f"  фото не скачалось ({pid}): {e}", file=sys.stderr)
            continue
        im.thumbnail((800, 800))
        im.save(os.path.join(ROOT, rel), "WEBP", quality=74, method=5)
        paths.append(rel)
    return paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", type=int, help="брать посты новее этого номера")
    args = ap.parse_args()

    cats, prods = load_data()
    known = {p["id"] for p in prods}
    since = args.since if args.since is not None else max(known, default=0)
    print(f"Последний товар на сайте: пост {since}")

    found, before = {}, None
    for _ in range(MAX_PAGES):
        url = f"https://t.me/s/{CHANNEL}" + (f"?before={before}" if before else "")
        page_posts = parse_page(fetch(url))
        if not page_posts:
            break
        for p in page_posts:
            if p["id"] > since:
                found[p["id"]] = p
        oldest = min(p["id"] for p in page_posts)
        if oldest <= since or oldest == before:
            break
        before = oldest

    added = []
    for pid in sorted(found):
        p = found[pid]
        low = p["text"].lower()
        if pid in known or not p["imgs"]:
            continue
        pr = prices(p["text"])
        if not pr or any(w in low for w in EXCLUDE_WORDS):
            continue
        title = make_title(p["text"])
        if not title:
            continue
        photos = save_photos(pid, p["imgs"])
        if not photos:
            continue
        c = category(title, p["text"])
        if c not in cats:
            cats["other"] = "Разное"
        added.append({"id": pid, "t": title, "d": p["text"], "p": min(pr),
                      "m": len(set(pr)) > 1, "c": c, "i": photos, "dt": p["date"]})
        print(f"  + {pid} [{c}] {title} — {min(pr)} ₽")

    if not added:
        print("Новых товаров нет.")
        return
    prods = sorted(prods + added, key=lambda x: -x["id"])
    save_data(cats, prods)
    print(f"Добавлено товаров: {len(added)}. Всего на сайте: {len(prods)}.")


if __name__ == "__main__":
    main()
