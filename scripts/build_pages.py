#!/usr/bin/env python3
"""Собирает отдельную страницу для каждого товара (tovar/<id>.html),
картинки для превью ссылок (img/og/<id>.jpg) и sitemap.xml.

Адрес сайта берётся из файла CNAME (свой домен), а если его нет —
используется адрес на GitHub Pages. Запускается автоматически после
обновления каталога (см. .github/workflows/update-catalog.yml).
"""
import html
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = ROOT / "tovar"
OG = ROOT / "img" / "og"
GH_BASE = "https://tima324.github.io/napominanie-shop/"
SHOP = "Napominanie Shop"


def base_url():
    cname = ROOT / "CNAME"
    if cname.exists():
        host = cname.read_text().strip()
        if host:
            return f"https://{host}/"
    return GH_BASE


def load_js(path, var):
    text = (ROOT / path).read_text(encoding="utf-8")
    m = re.search(r"window\." + var + r"\s*=\s*(.*?);\s*(?:\n|$)", text, re.S)
    return json.loads(m.group(1))


def config():
    text = (ROOT / "index.html").read_text(encoding="utf-8")
    get = lambda k: re.search(k + r':\s*"([^"]*)"', text).group(1)
    metrika = re.search(r"<!-- Yandex.Metrika counter -->.*?<!-- /Yandex.Metrika counter -->", text, re.S)
    return {"tg": get("telegram"), "wa": get("whatsapp"), "channel": get("channel"),
            "metrika": metrika.group(0) if metrika else ""}


def phone(n):
    return f"+{n[0]} {n[1:4]} {n[4:7]}-{n[7:9]}-{n[9:11]}" if len(n) == 11 else "+" + n


def fmt_price(p):
    return f"{p:,}".replace(",", " ") + " ₽"


def og_image(p):
    """JPEG 480px для превью в мессенджерах (WhatsApp плохо понимает webp)."""
    out = OG / f"{p['id']}.jpg"
    if out.exists() or not p.get("i"):
        return out if out.exists() else None
    try:
        from PIL import Image
    except ImportError:
        return None
    src = ROOT / p["i"][0]
    if not src.exists():
        return None
    im = Image.open(src).convert("RGB")
    im.thumbnail((480, 480))
    OG.mkdir(parents=True, exist_ok=True)
    im.save(out, "JPEG", quality=74, optimize=True, progressive=True)
    return out


CSS = """
:root{color-scheme:light dark;--night:#0f0a0c;--night2:#4a1024;--wine:#7a1834;--gold:#cfa04a;--gold2:#f3d58f;
--cream:#fbf8f6;--card:#fff;--ink:#1d1416;--ink2:#4b3d41;--muted:#7f6d72;--line:#efe4e4;--ph:#f4ecec;--shadow:rgba(60,20,30,.08);--warn:#fff7e6;--soldbg:#fbecee;--soldtx:#8a1f36}
@media (prefers-color-scheme:dark){:root{--cream:#0c090a;--card:#171113;--ink:#f4eced;--ink2:#d8cacd;--muted:#a8969b;--line:#2b2024;--ph:#211a1c;--shadow:rgba(0,0,0,.4);--warn:#241c12;--soldbg:#2e1519;--soldtx:#f2a3b0}}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;background:var(--cream);color:var(--ink);-webkit-font-smoothing:antialiased}
a{color:inherit}img{display:block;max-width:100%}
.wrap{max-width:1100px;margin:0 auto;padding:0 18px}
header{position:sticky;top:0;z-index:5;background:rgba(15,10,12,.93);-webkit-backdrop-filter:blur(10px);backdrop-filter:blur(10px);border-bottom:1px solid rgba(207,160,74,.35)}
header .wrap{display:flex;align-items:center;gap:10px;height:60px}
.brand{display:flex;align-items:center;gap:10px;text-decoration:none;margin-right:auto}
.brand img{width:38px;height:38px;border-radius:50%;border:1.5px solid var(--gold)}
.brand b{font-family:Georgia,serif;font-size:19px;background:linear-gradient(180deg,var(--gold2),var(--gold));-webkit-background-clip:text;background-clip:text;color:transparent}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;border:0;border-radius:999px;padding:13px 18px;font:600 16px/1 inherit;font-family:inherit;text-decoration:none;cursor:pointer;white-space:nowrap}
.btn svg{width:19px;height:19px;flex:none}
.btn-tg{background:#229ED9;color:#fff}.btn-wa{background:#25D366;color:#fff}
.btn-gold{background:linear-gradient(180deg,var(--gold2),var(--gold));color:#2a1e08}
.btn-line{background:var(--card);color:var(--ink);border:1.5px solid var(--line)}
header .btn{padding:9px 11px}header .btn span{display:none}
@media (min-width:600px){header .btn span{display:inline}header .btn{padding:9px 14px;font-size:14px}}
.crumbs{font-size:14px;color:var(--muted);padding:16px 0 10px}
.crumbs a{text-decoration:none;color:var(--muted)}.crumbs a:hover{color:var(--gold)}
.prod{display:grid;grid-template-columns:1.1fr 1fr;gap:28px;align-items:start;padding-bottom:30px}
@media (max-width:780px){.prod{grid-template-columns:1fr;gap:16px}}
.gal{background:var(--card);border-radius:18px;overflow:hidden;box-shadow:0 2px 12px var(--shadow)}
.gal .main{width:100%;aspect-ratio:1;object-fit:contain;background:var(--ph)}
.thumbs{display:flex;gap:8px;padding:10px;overflow-x:auto}
.thumbs img{width:64px;height:64px;object-fit:cover;border-radius:9px;cursor:pointer;opacity:.6;border:2px solid transparent}
.thumbs img.on{opacity:1;border-color:var(--gold)}
.info{display:flex;flex-direction:column;gap:14px}
.ctg{color:var(--gold);font-size:13px;text-transform:uppercase;letter-spacing:.8px;font-weight:600;text-decoration:none}
h1{margin:0;font-family:Georgia,serif;font-weight:normal;font-size:clamp(25px,4vw,32px);line-height:1.2}
.price{font-size:28px;font-weight:700}.price small{font-size:15px;font-weight:500;color:var(--muted)}
.sold{background:var(--soldbg);color:var(--soldtx);border-radius:10px;padding:10px 14px;font-size:15px}
.pre{background:var(--warn);color:var(--ink);border:1px solid #e9c77b;border-radius:10px;padding:10px 14px;font-size:15px;line-height:1.45}
.desc{white-space:pre-line;line-height:1.55;color:var(--ink2);font-size:15px;background:var(--card);border-radius:14px;padding:14px 16px;box-shadow:0 1px 6px var(--shadow)}
.buy{display:grid;gap:10px}
.row{display:flex;gap:10px;flex-wrap:wrap}.row .btn{flex:1 1 150px}
.note{font-size:13px;color:var(--muted);line-height:1.45}
.warn{background:var(--warn);border:1px solid var(--gold);border-radius:12px;padding:10px 14px;font-size:13.5px;line-height:1.45;color:var(--ink2)}
h2{font-family:Georgia,serif;font-weight:normal;font-size:26px;margin:10px 0 14px}
h2::after{content:"";display:block;width:48px;height:3px;border-radius:3px;background:linear-gradient(90deg,var(--wine),var(--gold),var(--gold2));margin-top:8px}
.rel{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:12px;padding-bottom:40px}
@media (max-width:520px){.rel{grid-template-columns:1fr 1fr;gap:10px}}
.rc{background:var(--card);border-radius:16px;overflow:hidden;text-decoration:none;box-shadow:0 2px 12px var(--shadow);display:flex;flex-direction:column}
.rc img{width:100%;aspect-ratio:1;object-fit:cover;background:var(--ph)}
.rc span{padding:10px 12px 4px;font-size:14px;font-weight:600;line-height:1.3;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.rc b{padding:0 12px 12px;font-size:15px}
footer{background:linear-gradient(180deg,var(--night),#1c0a11);color:#cbb9be;padding:26px 0;font-size:14px;border-top:1px solid rgba(207,160,74,.25)}
footer a{color:#fff;text-decoration:none}
footer .wrap{display:flex;gap:14px 22px;flex-wrap:wrap;align-items:center}
"""

ICONS = """<svg width="0" height="0" style="position:absolute">
<symbol id="i-tg" viewBox="0 0 24 24"><path fill="currentColor" d="M21.9 4.3 18.7 19.4c-.2 1.1-.9 1.3-1.8.8l-4.9-3.6-2.4 2.3c-.3.3-.5.5-1 .5l.3-5 9.2-8.3c.4-.4-.1-.6-.6-.2L6.2 13 1.3 11.5c-1.1-.3-1.1-1.1.2-1.6L20.6 2.6c.9-.3 1.7.2 1.3 1.7z"/></symbol>
<symbol id="i-wa" viewBox="0 0 24 24"><path fill="currentColor" d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2zm0 18.2a8.2 8.2 0 0 1-4.2-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8-.2-.1-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.3-.4.2-.4.7-1.3.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2c0 1.3.9 2.5 1 2.7.1.2 1.8 2.8 4.4 3.9 1.6.7 2.3.8 3.1.6.5-.1 1.5-.6 1.7-1.2.2-.6.2-1.1.2-1.2-.1-.1-.2-.2-.5-.3z"/></symbol>
</svg>"""


def short_desc(p):
    d = re.sub(r"\s+", " ", p.get("d") or "").strip()
    if len(d) > 160:
        d = d[:157].rsplit(" ", 1)[0] + "…"
    return d or p["t"]


def page(p, cats, related, cfg, base):
    e = lambda s: html.escape(str(s), quote=True)
    pid = p["id"]
    url = f"{base}tovar/{pid}.html"
    cat = cats.get(p.get("c"), "Разное")
    price = ("от " if p.get("m") else "") + fmt_price(p["p"])
    title = f"{p['t']} — купить за {price} | {SHOP}"
    desc = f"{p['t']}, {price}. {short_desc(p)} Заказ в Telegram или WhatsApp, отправка по России."
    og = og_image(p)
    og_url = f"{base}img/og/{pid}.jpg" if og else f"{base}img/og/site.jpg"
    imgs = [f"../{i}" for i in p.get("i", [])]
    sold = bool(p.get("s"))
    pre = bool(p.get("o")) and not sold          # закончился — можно оформить предзаказ
    text = (f"Ассаляму алейкум! Хочу оформить предзаказ: «{p['t']}» ({price}). "
            f"Напишите мне, пожалуйста, когда товар появится.\n{url}" if pre else
            f"Ассаляму алейкум! Интересует товар: «{p['t']}» ({price}).\n{url}")
    from urllib.parse import quote
    wa = f"https://wa.me/{cfg['wa']}?text={quote(text)}"
    tg = f"https://t.me/{cfg['tg']}?text={quote(text)}"
    post = f"https://t.me/{cfg['channel']}/{pid}"
    act = "Предзаказ" if pre else "Заказать"
    ld = {
        "@context": "https://schema.org", "@type": "Product", "name": p["t"],
        "description": short_desc(p), "image": [base + i for i in p.get("i", [])],
        "category": cat, "brand": {"@type": "Brand", "name": SHOP},
        "offers": {"@type": "Offer", "url": url, "priceCurrency": "RUB", "price": p["p"],
                   "availability": "https://schema.org/" + ("SoldOut" if sold else "PreOrder" if pre else "InStock")},
    }
    thumbs = "".join(
        f'<img src="{e(s)}" alt="" data-i="{k}"{" class=on" if k == 0 else ""} loading="lazy">'
        for k, s in enumerate(imgs)) if len(imgs) > 1 else ""
    rel = "".join(
        f'<a class="rc" href="{r["id"]}.html"><img src="../{e(r["i"][0])}" alt="{e(r["t"])}" loading="lazy">'
        f'<span>{e(r["t"])}</span><b>{"от " if r.get("m") else ""}{fmt_price(r["p"])}</b></a>'
        for r in related if r.get("i"))
    main_img = f'<img class="main" id="main" src="{e(imgs[0])}" alt="{e(p["t"])}">' if imgs else ""
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#0f0a0c">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="product">
<meta property="og:site_name" content="{SHOP}">
<meta property="og:title" content="{e(p['t'])} — {e(price)}">
<meta property="og:description" content="{e(short_desc(p))}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{og_url}">
<meta property="og:locale" content="ru_RU">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" type="image/png" href="../img/favicon.png"><link rel="apple-touch-icon" href="../img/apple-touch-icon.png">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
<style>{CSS}</style>
{cfg['metrika']}
</head>
<body>
{ICONS}
<header><div class="wrap">
  <a class="brand" href="../"><img src="../img/icon.png" alt=""><b>{SHOP}</b></a>
  <a class="btn btn-tg" href="https://t.me/{cfg['tg']}" target="_blank" rel="noopener"><svg><use href="#i-tg"/></svg><span>Telegram</span></a>
  <a class="btn btn-wa" href="https://wa.me/{cfg['wa']}" target="_blank" rel="noopener"><svg><use href="#i-wa"/></svg><span>WhatsApp</span></a>
</div></header>
<main class="wrap">
  <nav class="crumbs"><a href="../">Каталог</a> › <a href="../#cat-{e(p.get('c', ''))}">{e(cat)}</a></nav>
  <div class="prod">
    <div class="gal">{main_img}{f'<div class="thumbs" id="thumbs">{thumbs}</div>' if thumbs else ''}</div>
    <div class="info">
      <a class="ctg" href="../#cat-{e(p.get('c', ''))}">{e(cat)}</a>
      <h1>{e(p['t'])}</h1>
      <div class="price">{"<small>от </small>" if p.get("m") else ""}{fmt_price(p['p'])}</div>
      {'<div class="sold">Этот товар уже продан. Напишите нам — подскажем, будет ли снова или предложим похожий.</div>' if sold else ''}
      {'<div class="pre">🔔 <b>Товар закончился — ждём поступление.</b><br>Оформите предзаказ: мы напишем вам первыми, как только он придёт, и отложим для вас.</div>' if pre else ''}
      <div class="desc">{e(re.sub(r"(?im)^.*в\s+наличии.*(\n|$)", "", p.get('d') or '').strip() if pre else p.get('d') or '')}</div>
      <div class="buy">
        <a class="btn btn-wa" href="{e(wa)}" target="_blank" rel="noopener"><svg><use href="#i-wa"/></svg>{act} в WhatsApp</a>
        <a class="btn btn-tg" href="{e(tg)}" target="_blank" rel="noopener"><svg><use href="#i-tg"/></svg>{act} в Telegram</a>
        <div class="row">
          <a class="btn btn-gold" href="../#p{pid}">{"Открыть в каталоге" if pre or sold else "В корзину / в каталоге"}</a>
          <a class="btn btn-line" href="{post}" target="_blank" rel="noopener">Пост в канале</a>
        </div>
        <a class="btn btn-line" href="../#otzyv-{pid}"><b style="color:var(--gold);letter-spacing:2px">★★★★★</b> Оставить отзыв</a>
      </div>
      <div class="note">Оплата переводом на карту или по СБП после подтверждения наличия. Отправка по всей России.</div>
      <div class="warn">⚠️ Мы пишем только из Telegram @{e(cfg['tg'])} и WhatsApp {e(phone(cfg['wa']))}. Других аккаунтов у магазина нет.</div>
    </div>
  </div>
  {f'<h2>Похожие товары</h2><div class="rel">{rel}</div>' if rel else ''}
</main>
<footer><div class="wrap">
  <a href="../">← Весь каталог</a>
  <a href="https://t.me/{cfg['channel']}" target="_blank" rel="noopener">Telegram-канал</a>
  <a href="../privacy.html">Политика конфиденциальности</a>
  <span>© {SHOP}</span>
</div></footer>
<script>
(function(){{var t=document.getElementById('thumbs');if(!t)return;var m=document.getElementById('main');
t.onclick=function(ev){{var i=ev.target.closest('img');if(!i)return;m.src=i.src;
[].forEach.call(t.children,function(x){{x.classList.toggle('on',x===i)}});}};}})();
</script>
</body>
</html>
"""


def site_og():
    out = OG / "site.jpg"
    if out.exists():
        return
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return
    W, H = 1200, 630
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for y in range(H):
        for x in range(0, W, 4):
            t = min(1, max(0, (x / W) * .6 + (y / H) * .6 - .25))
            c = tuple(int(a + (b - a) * t) for a, b in zip((15, 10, 12), (74, 16, 36)))
            d.line([(x, y), (x + 3, y)], fill=c)
    logo = Image.open(ROOT / "img" / "logo.webp").convert("RGBA").resize((300, 300))
    mask = Image.new("L", (300, 300), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, 299, 299), fill=255)
    d.ellipse((86, 161, 394, 469), fill=(207, 160, 74))
    im.paste(logo, (90, 165), mask)

    def font(names, size):
        for n in names:
            for folder in ("/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/truetype/liberation/"):
                if os.path.exists(folder + n):
                    return ImageFont.truetype(folder + n, size)
        return ImageFont.load_default()
    serif = font(["DejaVuSerif.ttf", "LiberationSerif-Regular.ttf"], 72)
    sans = font(["DejaVuSans.ttf", "LiberationSans-Regular.ttf"], 34)
    d.text((450, 200), "Napominanie", font=serif, fill=(243, 213, 143))
    d.text((450, 285), "Shop", font=serif, fill=(243, 213, 143))
    d.text((452, 395), "Исламские книги, декор к Рамадану,", font=sans, fill=(234, 221, 225))
    d.text((452, 440), "посуда и подарки", font=sans, fill=(234, 221, 225))
    OG.mkdir(parents=True, exist_ok=True)
    im.save(out, "JPEG", quality=85, optimize=True)


def yml_feed(prods, cats, base):
    """Фид товаров для Яндекса (формат YML): Яндекс Товары / Вебмастер."""
    from datetime import datetime, timezone, timedelta
    e = lambda x: html.escape(str(x), quote=True)
    ids = {c: n for n, c in enumerate(cats, 1)}
    now = datetime.now(timezone(timedelta(hours=3))).strftime("%Y-%m-%dT%H:%M+03:00")
    out = [f'<?xml version="1.0" encoding="UTF-8"?>', f'<yml_catalog date="{now}">', "<shop>",
           f"<name>{e(SHOP)}</name>", f"<company>{e(SHOP)}</company>", f"<url>{base}</url>",
           '<currencies><currency id="RUR" rate="1"/></currencies>', "<categories>"]
    out += [f'<category id="{ids[c]}">{e(n)}</category>' for c, n in cats.items()]
    out += ["</categories>", "<offers>"]
    for p in prods:
        if not p.get("p") or not p.get("i") or p.get("s"):
            continue
        og = OG / f"{p['id']}.jpg"
        pics = [f"{base}img/og/{p['id']}.jpg"] if og.exists() else []
        pics += [base + i for i in p["i"][:9]]
        desc = re.sub(r"\s+", " ", p.get("d") or p["t"]).strip()
        if p.get("m"):
            desc = "Несколько вариантов, цена от " + fmt_price(p["p"]) + ". " + desc
        out.append(f'<offer id="{p["id"]}" available="true">')
        out.append(f"<name>{e(p['t'])}</name>")
        out.append(f"<url>{base}tovar/{p['id']}.html</url>")
        out.append(f"<price>{p['p']}</price><currencyId>RUR</currencyId>")
        out.append(f"<categoryId>{ids.get(p.get('c'), ids['other'])}</categoryId>")
        out += [f"<picture>{e(u)}</picture>" for u in pics]
        out.append("<delivery>true</delivery><pickup>false</pickup>")
        out.append(f"<description>{e(desc[:3000])}</description>")
        out.append("</offer>")
    out += ["</offers>", "</shop>", "</yml_catalog>", ""]
    (ROOT / "feed.xml").write_text("\n".join(out), encoding="utf-8")


def vk_feed(prods, cats, base):
    """vk.xml — фид для импорта в «Товары» VK: только товары, которых там ещё нет
    (список в scripts/vk_skip.txt), фото в JPEG не меньше 400px (VK не берёт webp)."""
    from datetime import datetime, timezone, timedelta
    skip_f = ROOT / "scripts" / "vk_skip.txt"
    skip = set()
    if skip_f.exists():
        for line in skip_f.read_text(encoding="utf-8").splitlines():
            if not line.startswith("#"):
                skip.update(int(x) for x in line.split() if x.isdigit())
    try:
        from PIL import Image
    except ImportError:
        return
    vdir = ROOT / "img" / "vk"
    vdir.mkdir(exist_ok=True)
    e = lambda x: html.escape(str(x), quote=True)
    ids = {c: n for n, c in enumerate(cats, 1)}
    now = datetime.now(timezone(timedelta(hours=3))).strftime("%Y-%m-%dT%H:%M+03:00")
    out = ['<?xml version="1.0" encoding="UTF-8"?>', f'<yml_catalog date="{now}">', "<shop>",
           f"<name>{e(SHOP)}</name>", f"<company>{e(SHOP)}</company>", f"<url>{base}</url>",
           '<currencies><currency id="RUR" rate="1"/></currencies>', "<categories>"]
    out += [f'<category id="{ids[c]}">{e(n)}</category>' for c, n in cats.items()]
    out += ["</categories>", "<offers>"]
    keep = set()
    for p in prods:
        if p["id"] in skip or not p.get("p") or not p.get("i") or p.get("s"):
            continue
        pics = []
        for k, rel in enumerate(p["i"][:3]):
            dst = vdir / f"{p['id']}-{k}.jpg"
            keep.add(dst.name)
            if not dst.exists():
                try:
                    im = Image.open(ROOT / rel).convert("RGB")
                    w, h = im.size
                    if min(w, h) < 400:
                        side = max(400, w, h)
                        bg = Image.new("RGB", (side, side), (255, 255, 255))
                        bg.paste(im, ((side - w) // 2, (side - h) // 2))
                        im = bg
                    im.save(dst, "JPEG", quality=78, optimize=True, progressive=True)
                except Exception:  # noqa: BLE001
                    continue
            pics.append(f"{base}img/vk/{dst.name}")
        if not pics:
            continue
        desc = (p.get("d") or p["t"]).strip()
        if len(desc) < 10:
            desc = p["t"] + ". " + desc
        out.append(f'<offer id="{p["id"]}" available="true">')
        out.append(f"<name>{e(p['t'][:100])}</name>")
        out.append(f"<url>{base}tovar/{p['id']}.html</url>")
        out.append(f"<price>{p['p']}</price><currencyId>RUR</currencyId>")
        out.append(f"<categoryId>{ids.get(p.get('c'), ids['other'])}</categoryId>")
        out += [f"<picture>{e(u)}</picture>" for u in pics]
        out.append(f"<description>{e(desc[:3000])}</description>")
        out.append("</offer>")
    out += ["</offers>", "</shop>", "</yml_catalog>", ""]
    (ROOT / "vk.xml").write_text("\n".join(out), encoding="utf-8")
    # старые фото не удаляем: VK мог взять их по ссылке для уже загруженных товаров


def main():
    base = base_url()
    cfg = config()
    cats = load_js("products.js", "CATEGORIES")
    cats.setdefault("other", "Разное")
    prods = load_js("products.js", "PRODUCTS")
    PAGES.mkdir(exist_ok=True)
    site_og()
    keep = set()
    for p in prods:
        same = [r for r in prods if r.get("c") == p.get("c") and r["id"] != p["id"] and not r.get("s")]
        same.sort(key=lambda r: abs(r["id"] - p["id"]))
        name = f"{p['id']}.html"
        keep.add(name)
        new = page(p, cats, same[:8], cfg, base)
        f = PAGES / name
        if not f.exists() or f.read_text(encoding="utf-8") != new:
            f.write_text(new, encoding="utf-8")
    for f in PAGES.glob("*.html"):
        if f.name not in keep:
            f.unlink()
    ids = {str(p["id"]) for p in prods}
    if OG.exists():
        for f in OG.glob("*.jpg"):
            if f.stem != "site" and f.stem not in ids:
                f.unlink()

    # sitemap
    last = max((p.get("dt", "") for p in prods), default="")
    urls = [f"  <url><loc>{base}</loc>{f'<lastmod>{last}</lastmod>' if last else ''}<changefreq>daily</changefreq><priority>1.0</priority></url>"]
    for p in sorted(prods, key=lambda r: -r["id"]):
        lm = f"<lastmod>{p['dt']}</lastmod>" if p.get("dt") else ""
        urls.append(f"  <url><loc>{base}tovar/{p['id']}.html</loc>{lm}<priority>0.7</priority></url>")
    urls.append(f"  <url><loc>{base}privacy.html</loc><changefreq>yearly</changefreq><priority>0.2</priority></url>")
    (ROOT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls) + "\n</urlset>\n", encoding="utf-8")

    # robots.txt и адреса в index.html
    robots = ROOT / "robots.txt"
    r = robots.read_text(encoding="utf-8")
    robots.write_text(re.sub(r"Sitemap: .*", f"Sitemap: {base}sitemap.xml", r), encoding="utf-8")
    idx = ROOT / "index.html"
    s = idx.read_text(encoding="utf-8")
    s2 = re.sub(r'<link rel="canonical" href="[^"]*">', f'<link rel="canonical" href="{base}">', s)
    s2 = re.sub(r'<meta property="og:image" content="[^"]*">', f'<meta property="og:image" content="{base}img/og/site.jpg">', s2)
    if '<meta property="og:url"' in s2:
        s2 = re.sub(r'<meta property="og:url" content="[^"]*">', f'<meta property="og:url" content="{base}">', s2)
    else:
        s2 = s2.replace('<meta property="og:image"', f'<meta property="og:url" content="{base}">\n<meta property="og:type" content="website">\n<meta property="og:image"', 1)
    # products.js?v=… — чтобы телефоны не показывали старый каталог из кэша
    import hashlib
    ver = hashlib.md5((ROOT / "products.js").read_bytes()).hexdigest()[:8]
    s2 = re.sub(r'<script src="products\.js(?:\?v=\w+)?"></script>', f'<script src="products.js?v={ver}"></script>', s2)
    if s2 != s:
        idx.write_text(s2, encoding="utf-8")
    yml_feed(prods, cats, base)
    vk_feed(prods, cats, base)
    print(f"Страниц товаров: {len(prods)}, адрес: {base}")


if __name__ == "__main__":
    main()
