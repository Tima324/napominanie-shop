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
MAX_PAGES = 80  # потолок страниц ленты за один запуск
UA = "Mozilla/5.0 (compatible; catalog-updater)"

HEADER = (
    "// Каталог товаров. Собран из канала t.me/napominanie_shop\n"
    "// Поля: id — номер поста, t — название, d — описание, p — цена (руб.), "
    "m — несколько цен (\"от\"), c — категория, i — фото, s — продано, o — закончился (предзаказ), h — скрыт из каталога\n"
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
    # «5 650 ₽ → 4 890 ₽ (выгода 760 ₽)»: старая цена и сумма выгоды — не цена товара
    text = re.sub(r"\(?\s*(?:выгода|экономия|скидка)\s*:?\s*[\d\s ]+\s*(?:₽|руб\w*|р\b\.?)\s*\)?", "", text, flags=re.I)
    text = re.sub(r"[\d\s ]+\s*(?:₽|руб\w*|р\b\.?)\s*(?:→|->|⟶|➡️?)", "", text)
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


def save_photos(pid, urls, folder="p", limit=MAX_PHOTOS):
    os.makedirs(os.path.join(ROOT, "img", folder), exist_ok=True)
    paths = []
    for n, url in enumerate(urls[:limit]):
        rel = f"img/{folder}/{pid}-{n}.webp"
        try:
            im = Image.open(io.BytesIO(fetch(url, binary=True))).convert("RGB")
        except Exception as e:  # noqa: BLE001
            print(f"  фото не скачалось ({pid}): {e}", file=sys.stderr)
            continue
        im.thumbnail((800, 800))
        im.save(os.path.join(ROOT, rel), "WEBP", quality=74, method=5)
        paths.append(rel)
    return paths


# ---------- отзывы ----------
REVIEWS = os.path.join(ROOT, "reviews.js")
MAX_REVIEWS = 40
REVIEW_WORDS = ["отзыв", "заказ клиента", "заказик", "забирают", "отправка клиенту",
                "пользуйтесь во благо", "клиент приобрел", "клиент приобрёл"]


def load_reviews():
    if not os.path.exists(REVIEWS):
        return []
    src = open(REVIEWS, encoding="utf-8").read()
    m = re.search(r"window\.REVIEWS\s*=\s*(\[.*\]);", src, re.S)
    return json.loads(m.group(1)) if m else []


def save_reviews(revs):
    body = json.dumps(revs, ensure_ascii=False, separators=(",", ":")).replace("},{", "},\n{")
    with open(REVIEWS, "w", encoding="utf-8") as f:
        f.write("// Отзывы и заказы клиентов из канала. Добавляет scripts/update_catalog.py\n")
        f.write("window.REVIEWS = " + body + ";\n")


def is_review(p):
    low = p["text"].lower()
    if re.search(r"остав(ьте|ить|ляйте) отзыв", low):  # наши обращения «оставьте отзыв» — не отзыв
        return False
    return bool(p["imgs"]) and not prices(p["text"]) and any(w in low for w in REVIEW_WORDS)


# ---------- «продано» ----------
SOLD = re.compile(r"(продано|продан[аы]?\b|нет в наличии|закончил(ись|ась|ся)|распродан)", re.I)
BACK = re.compile(r"(снова в наличии|опять в наличии|поступлени)", re.I)


def is_sold(text):
    return bool(SOLD.search(text)) and not BACK.search(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", type=int, help="брать посты новее этого номера")
    args = ap.parse_args()

    cats, prods = load_data()
    revs = load_reviews()
    by_id = {p["id"]: p for p in prods}
    known_rev = {r["id"] for r in revs}
    since = args.since if args.since is not None else max(by_id, default=0)
    oldest_needed = min(by_id, default=since)  # чтобы проверить «продано» у всех товаров
    print(f"Последний товар на сайте: пост {since}")

    found, before, complete = {}, None, False
    for _ in range(MAX_PAGES):
        url = f"https://t.me/s/{CHANNEL}" + (f"?before={before}" if before else "")
        page_posts = parse_page(fetch(url))
        if not page_posts:
            break
        for p in page_posts:
            found[p["id"]] = p
        oldest = min(p["id"] for p in page_posts)
        if oldest <= oldest_needed:
            complete = True
            break
        if oldest == before:
            break
        before = oldest
        time.sleep(1)

    changes = 0

    # 1) новые товары
    added = []
    for pid in sorted(found):
        p = found[pid]
        low = p["text"].lower()
        if pid <= since or pid in by_id or not p["imgs"]:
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
        item = {"id": pid, "t": title, "d": p["text"], "p": min(pr),
                "m": len(set(pr)) > 1, "c": c, "i": photos, "dt": p["date"]}
        if is_sold(p["text"]):
            item["s"] = 1
        added.append(item)
        print(f"  + {pid} [{c}] {title} — {min(pr)} ₽")

    # 2) изменения в уже добавленных постах: цена, текст, «продано»
    for pid, item in by_id.items():
        p = found.get(pid)
        if not p:
            continue
        pr = prices(p["text"])
        if pr and p["text"] != item["d"] and not item.get("lock"):  # lock — текст/цену правили вручную
            item["d"], item["p"], item["m"] = p["text"], min(pr), len(set(pr)) > 1
            changes += 1
            print(f"  ~ {pid} обновлён текст/цена: {item['p']} ₽")
        sold = is_sold(p["text"])
        if sold != bool(item.get("s")):
            if sold:
                item["s"] = 1
            else:
                item.pop("s", None)
            changes += 1
            print(f"  {'×' if sold else '✓'} {pid} {item['t']}: {'продано' if sold else 'снова в наличии'}")

    # 3) посты, удалённые из канала, — убираем с сайта (только при полном просмотре канала)
    newest_seen = max(found, default=0)
    gone = [pid for pid in by_id if complete and oldest_needed <= pid <= newest_seen and pid not in found]
    if len(gone) > 10:
        print(f"  ! пропало сразу {len(gone)} постов — похоже на сбой, ничего не удаляю")
        gone = []
    for pid in gone:
        print(f"  - {pid} {by_id[pid]['t']}: пост удалён из канала")
        del by_id[pid]
        changes += 1

    # 4) отзывы
    new_revs = []
    for pid in sorted(found):
        p = found[pid]
        if pid in known_rev or not is_review(p):
            continue
        photos = save_photos(pid, p["imgs"], folder="r", limit=1)
        if photos:
            new_revs.append({"id": pid, "d": p["text"], "i": photos, "dt": p["date"]})
            print(f"  ★ отзыв {pid}")
    if new_revs:
        revs = sorted(revs + new_revs, key=lambda x: -x["id"])
        for old in revs[MAX_REVIEWS:]:
            for f in old["i"]:
                try:
                    os.remove(os.path.join(ROOT, f))
                except OSError:
                    pass
        revs = revs[:MAX_REVIEWS]
        save_reviews(revs)

    if not added and not changes and not new_revs:
        print("Изменений нет.")
        return
    prods = sorted(list(by_id.values()) + added, key=lambda x: -x["id"])
    save_data(cats, prods)
    print(f"Новых товаров: {len(added)}, изменений: {changes}, новых отзывов: {len(new_revs)}. "
          f"Всего товаров: {len(prods)}.")


if __name__ == "__main__":
    main()
