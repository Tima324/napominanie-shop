import json, re, os, sys, math
R = "/home/user/love-for-Allah/"
SC = "/tmp/claude-0/s/858120509165/scratchpad/"
P = json.loads(re.search(r"window\.PRODUCTS\s*=\s*(\[.*\]);", open(R + "products.js").read(), re.S).group(1))
CATS = json.loads(re.search(r"window\.CATEGORIES\s*=\s*(\{.*?\});", open(R + "products.js").read(), re.S).group(1))
ORIG = {q["id"]: q["i"] for q in json.loads(re.search(r"window\.PRODUCTS\s*=\s*(\[.*\]);", open(SC + "products.orig.js").read(), re.S).group(1))}
ST = json.load(open(SC + "cut_stats.json"))
E = re.compile(r"[\U0001F000-\U0001FFFF☀-➿⬀-⯿️‍*]+")
COLORS = [("Белый", (240, 240, 236)), ("Молочный", (238, 228, 210)), ("Бежевый", (214, 192, 160)), ("Золотой", (200, 160, 70)),
          ("Серебристый", (180, 182, 186)), ("Серый", (128, 128, 132)), ("Графит", (70, 72, 78)), ("Чёрный", (25, 25, 28)),
          ("Коричневый", (110, 70, 45)), ("Бордовый", (110, 25, 40)), ("Красный", (190, 40, 40)), ("Розовый", (225, 160, 185)),
          ("Пудровый", (225, 195, 190)), ("Сиреневый", (170, 130, 200)), ("Фиолетовый", (110, 60, 140)), ("Синий", (35, 60, 130)),
          ("Голубой", (130, 180, 220)), ("Бирюзовый", (40, 150, 150)), ("Зелёный", (40, 120, 70)), ("Изумрудный", (20, 80, 60)),
          ("Оливковый", (110, 115, 60)), ("Жёлтый", (230, 200, 60)), ("Оранжевый", (225, 120, 40))]
def cname(rgb):
    return min(COLORS, key=lambda c: sum((a - b) ** 2 for a, b in zip(c[1], rgb)))
MAT = [("бархат", "бархат"), ("плюш", "плюш"), ("кож", "кожа"), ("дерев", "дерево"), ("акрил", "акрил"), ("керами", "керамика"),
       ("хрустал", "хрусталь"), ("стекл", "стекло"), ("металл", "металл"), ("атлас", "атлас"), ("фарфор", "фарфор"),
       ("хлопок", "хлопок"), ("гобелен", "гобелен"), ("латун", "латунь"), ("мрамор", "мрамор"), ("крафт", "крафт-бумага")]
def facts(p):
    d = E.sub("", p["d"]); low = d.lower(); f = []; badges = []
    m = re.search(r"(\d+[.,]?\d*\s*[хxХX×*/]\s*\d+[.,]?\d*(?:\s*[хxХX×*]\s*\d+[.,]?\d*)?)\s*(см|мм|м)\b", d)
    if m:
        v = re.sub(r"\s*[хxХX×*/]\s*", " × ", m.group(1)) + " " + m.group(2)
        f.append(("📐", "Размер", v)); badges.append(v)
    m = re.search(r"(?:страниц|стр)\.?\s*:?\s*(\d{2,4})|(\d{2,4})\s*стр", low)
    if m:
        v = (m.group(1) or m.group(2)) + " стр."; f.append(("📖", "Страниц", v[:-5])); badges.append(v)
    m = re.search(r"(\d{2,4})\s*мл", low)
    if m: f.append(("💧", "Объём", m.group(1) + " мл")); badges.append(m.group(1) + " мл")
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*м\b(?!л)", low)
    if m and not any(x[1] == "Размер" for x in f): f.append(("📏", "Длина", m.group(1) + " м"))
    m = re.search(r"(\d+)\s*в\s*1\b|(\d+)\s*шт\b", low)
    if m:
        v = (m.group(1) + " в 1") if m.group(1) else (m.group(2) + " шт."); f.append(("📦", "В комплекте", v)); badges.append(v)
    m = re.search(r"цвет[аы]?\s*:\s*([^\n|]+)", low)
    if m:
        v = m.group(1).strip(" .").replace(" и ", ", "); f.append(("🎨", "Цвета", v)); badges.append(f"{len(re.split(r',', v))} цвета" if ',' in v else v)
    mats = [n for k, n in MAT if k in low]
    if mats: f.append(("🧵", "Материал", ", ".join(dict.fromkeys(mats)))); badges.append(mats[0].capitalize())
    if re.search(r"светит|светодиод|led|подсвет|мерца|гирлянд|светильник|фонар", low):
        f.append(("💡", "Свет", "светится" if re.search(r"светит|светодиод|led|подсвет|мерца", low) else "с подсветкой"))
        if re.search(r"светит|светодиод|led|подсвет|мерца", low): badges.append("Светится")
    if "ручная работа" in low or "ручной работы" in low: f.append(("✋", "Работа", "ручная")); badges.append("Ручная работа")
    if "вышив" in low: f.append(("🪡", "Вышивка", "есть" + (", на заказ" if "заказ" in low else ""))); badges.append("Вышивка")
    if re.search(r"арабск", low): f.append(("✍️", "Надпись", "на арабском"))
    items = [E.sub("", x).strip(" •▫-–·\t") for x in re.findall(r"(?m)^\s*[•▫·]\s*(.+)$", p["d"])]
    return f, badges, items
def good(key):
    s = ST.get(key) or {}
    return "edges" in s and s["edges"] == 0 and key not in REJECT and .08 <= s["cov"] <= .85 and os.path.exists(SC + "cut/" + key + ".png")
def name_of(p):
    t = E.sub("", p["t"]).strip(" .!")
    return t[:1].upper() + t[1:]
REJECT = set(json.load(open(SC + "reject.json"))) if os.path.exists(SC + "reject.json") else set()
LABELS = {4304: ["Розовый", "Графит", "Изумруд", "Чёрный"], 4343: ["Белый", "Чёрный"], 4118: ["Белый", "Чёрный · серебро", "Чёрный · золото"]}
LIGHT = json.load(open(SC + "light.json"))
spec = []
for p in P:
    keys = [os.path.basename(f).rsplit(".", 1)[0] for f in ORIG.get(p["id"], p["i"]) if "img/p/" in f and not f.endswith("-s.webp")]
    goods = [k for k in keys if good(k)]
    f, badges, items = facts(p)
    if len(items) >= 2 and re.search(r"набор", p["t"], re.I):
        goods = []          # у наборов — готовый коллаж
    c = {"id": p["id"], "name": name_of(p), "sub": CATS.get(p["c"], "") if p["c"] != "other" else "", "keys": keys, "goods": goods,
         "badges": list(dict.fromkeys(badges))[:3], "feats": f[:4], "items": items[:6], "multi": bool(p.get("m"))}
    if len(goods) >= 2:
        cols = [ST[k]["color"] for k in goods[:4]]
        spread = max(math.dist(a, b) for a in cols for b in cols)
        c["colors"] = [[k, "", "#%02x%02x%02x" % tuple(ST[k]["color"])] for k in goods[:4]]
        c["colors_title"] = "Варианты" if spread > 60 or p.get("m") else "Со всех сторон"
        if p["id"] in LABELS and len(LABELS[p["id"]]) == len(c["colors"]):
            c["colors_title"] = "Цвета на выбор"
            for x, n in zip(c["colors"], LABELS[p["id"]]): x[1] = n
    if goods and max(LIGHT.get(k, 0) for k in goods[:4]) > .33: c["dark"] = True   # светлый товар — на тёмный фон
    spec.append(c)
json.dump(spec, open(SC + "spec_all.json", "w"), ensure_ascii=False, indent=0)
print(len(spec), sum(1 for c in spec if c["goods"]), sum(1 for c in spec if len(c["feats"]) >= 2), sum(1 for c in spec if c.get("colors")))
