import json, sys, os, html
D = os.path.dirname(os.path.abspath(__file__))
LOGO = "file:///home/user/love-for-Allah/img/logo.png"
CSS = """
*{box-sizing:border-box;margin:0}body{width:1080px;height:1080px}
.s{width:1080px;height:1080px;position:relative;overflow:hidden;font-family:Inter,sans-serif;color:#2a1419;
 background:radial-gradient(ellipse 70% 55% at 50% 42%,#fffaf2 0%,#f6ebdd 55%,#ead9c4 100%)}
.s::before{content:"";position:absolute;inset:0;opacity:.06;background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='90' height='90' viewBox='0 0 80 80'%3E%3Cg fill='none' stroke='%238a5a2b' stroke-width='1.2'%3E%3Crect x='25' y='25' width='30' height='30'/%3E%3Crect x='25' y='25' width='30' height='30' transform='rotate(45 40 40)'/%3E%3C/g%3E%3C/svg%3E")}
.brand{position:absolute;left:48px;top:44px;display:flex;align-items:center;gap:14px;z-index:5}
.brand img{width:62px;height:62px;border-radius:50%;border:2px solid #d9b46a}
.brand b{font-family:Caladea,"DejaVu Serif",serif;font-size:25px;line-height:1.05;color:#7a1f35;font-weight:700}
.pod{position:absolute;left:50%;transform:translateX(-50%)}
.pod .top{position:absolute;left:0;right:0;top:0;border-radius:50%;
 background:radial-gradient(ellipse at 50% 40%,#fffdf8 0%,#f3e6d3 60%,#e3cba9 100%);box-shadow:inset 0 -6px 14px rgba(150,100,40,.25),0 0 0 3px #d8b06a}
.pod .side{position:absolute;left:0;right:0;border-radius:0 0 50% 50%/0 0 100% 100%;
 background:linear-gradient(90deg,#c9a77a 0%,#efe0c9 30%,#fff8ec 50%,#e9d5b8 72%,#b8916a 100%);box-shadow:0 30px 50px rgba(90,50,20,.28)}
.pod .rim{position:absolute;left:0;right:0;height:10px;background:linear-gradient(90deg,#a87b35,#f3d58f,#c9973f,#f3d58f,#a87b35)}
.prod{position:absolute;left:50%;transform:translateX(-50%);filter:drop-shadow(0 26px 22px rgba(70,35,15,.35)) drop-shadow(0 6px 6px rgba(70,35,15,.25));object-fit:contain}
.glow{position:absolute;left:50%;transform:translateX(-50%);border-radius:50%;background:radial-gradient(closest-side,rgba(255,255,255,.95),rgba(255,255,255,0));}
h1{font-family:Caladea,"DejaVu Serif",serif;font-weight:700;color:#3a0d18}
.chips{display:flex;gap:12px;flex-wrap:wrap}
.chip{padding:12px 22px;border-radius:40px;background:#fff;border:1.5px solid #e2c48a;font-size:24px;font-weight:600;color:#5a2030;box-shadow:0 4px 14px rgba(120,70,30,.10)}
.chip.gold{background:linear-gradient(135deg,#f6dc9a,#d4a14a);border:0;color:#3a0d18}
.title{position:absolute;left:60px;right:60px;top:130px;font-size:56px;line-height:1.05}
.sub{font-family:Inter;font-weight:500;font-size:26px;color:#8a5a3a;margin-top:10px;letter-spacing:.3px}
.price{position:absolute;right:48px;top:44px;padding:14px 26px;border-radius:40px;background:#7a1f35;color:#fff;font-size:34px;font-weight:800;box-shadow:0 8px 20px rgba(122,31,53,.3)}
.bottom{position:absolute;left:60px;right:60px;bottom:56px}
.var{position:absolute;text-align:center}
.var .lab{display:inline-block;margin-top:14px;padding:9px 20px;border-radius:30px;background:#fff;border:1.5px solid #e2c48a;font-size:23px;font-weight:600;color:#5a2030}
.dot{display:inline-block;width:20px;height:20px;border-radius:50%;vertical-align:-3px;margin-right:9px;border:2px solid #fff;box-shadow:0 0 0 1.5px #c9a77a}
.feat{position:absolute;right:56px;top:250px;width:470px;display:flex;flex-direction:column;gap:22px}
.f{display:flex;gap:18px;align-items:center;background:rgba(255,255,255,.85);border-radius:24px;padding:20px 22px;border:1.5px solid #ecd6ad;box-shadow:0 8px 24px rgba(120,70,30,.10)}
.f i{flex:none;width:64px;height:64px;border-radius:50%;display:grid;place-items:center;font-style:normal;font-size:32px;background:linear-gradient(135deg,#7a1f35,#4a0d22);color:#f3d58f}
.f b{display:block;font-size:20px;color:#a0764a;text-transform:uppercase;letter-spacing:1.2px;font-weight:700}
.f span{display:block;font-size:28px;font-weight:600;color:#2a1419;line-height:1.2;margin-top:3px}
.photo{position:absolute;inset:150px 60px 150px;border-radius:36px;background-size:cover;background-position:center;box-shadow:0 30px 60px rgba(60,25,15,.35);border:8px solid #fff}
.dark{background:radial-gradient(ellipse at 80% 0%,rgba(212,160,70,.35),transparent 50%),linear-gradient(160deg,#2a0b16 20%,#5a1028);color:#fff}
.dark .brand b{color:#f3d58f}
.why{position:absolute;left:70px;right:70px;top:300px;display:grid;grid-template-columns:1fr 1fr;gap:26px}
.w{border-radius:28px;padding:30px;background:linear-gradient(145deg,rgba(255,255,255,.13),rgba(255,255,255,.04));border:1px solid rgba(243,213,143,.35)}
.w i{font-style:normal;font-size:52px}.w b{display:block;font-size:30px;color:#f3d58f;margin-top:12px}.w span{display:block;font-size:23px;color:rgba(255,255,255,.82);margin-top:6px;line-height:1.35}
.dk{background:radial-gradient(ellipse 60% 50% at 50% 45%,#7a2240 0%,#4a0f22 55%,#2a0712 100%);color:#fff}
.dk .brand b{color:#f3d58f}.dk h1{color:#fff}.dk .sub{color:#e9c98a}
.dk .glow{background:radial-gradient(closest-side,rgba(243,213,143,.28),rgba(243,213,143,0))}
.dk .pod .top{background:radial-gradient(ellipse at 50% 40%,#8a3050 0%,#5a1530 60%,#3a0a1c 100%);box-shadow:inset 0 -6px 14px rgba(0,0,0,.35),0 0 0 3px #d8b06a}
.dk .pod .side{background:linear-gradient(90deg,#2a0712 0%,#5a1530 30%,#7a2a48 50%,#4a1028 72%,#22050f 100%);box-shadow:0 30px 50px rgba(0,0,0,.45)}
.dk .prod{filter:drop-shadow(0 26px 22px rgba(0,0,0,.5)) drop-shadow(0 6px 6px rgba(0,0,0,.35))}
.dk .f{background:rgba(255,255,255,.08);border-color:rgba(243,213,143,.4);box-shadow:none}
.dk .f b{color:#e9c98a}.dk .f span{color:#fff}
.dk .f i{background:linear-gradient(135deg,#f6dc9a,#d4a14a);color:#3a0d18}
"""
def podium(cx_w, top_y, h_top=90, h_side=70, rim=True):
    return (f'<div class="pod" style="width:{cx_w}px;top:{top_y}px;height:{h_top/2+h_side}px">'
            f'<div class="side" style="top:{h_top/2}px;height:{h_side}px"></div>'
            + (f'<div class="rim" style="top:{h_top/2+h_side-6}px;border-radius:0 0 50% 50%/0 0 100% 100%;opacity:.0"></div>' if rim else '')
            + f'<div class="top" style="height:{h_top}px"></div></div>')
SC = "file:///tmp/claude-0/s/858120509165/scratchpad/cut/"
PI = "file:///home/user/love-for-Allah/img/p/"
def chips(xs, center=True):
    return f'<div class="chips" style="justify-content:{"center" if center else "flex-start"}">' + ''.join(
        f'<span class="chip{" gold" if k==0 else ""}">{html.escape(x)}</span>' for k, x in enumerate(xs)) + '</div>'
BR = f'<div class="brand"><img src="{LOGO}"><b>Napominanie<br>Shop</b></div>'
def badges(c):
    return c["badges"] or ([c["sub"]] if c["sub"] else [])
def hero(c):
    if c["goods"]:
        top = 760
        return f"""<div class="s">{BR}
<div class="glow" style="width:900px;height:700px;top:120px"></div>
{podium(640, top)}
<img class="prod" src="{SC}{c['goods'][0]}.png" style="max-width:700px;max-height:600px;bottom:{1080-top-58}px">
<div class="bottom" style="bottom:40px;text-align:center">{chips(badges(c))}</div></div>"""
    return f"""<div class="s">{BR}
<div class="photo" style="inset:130px 70px 150px;background-image:url('{PI}{c['keys'][0]}.webp')"></div>
<div class="bottom" style="bottom:48px;text-align:center">{chips(badges(c))}</div></div>"""
def colors(c):
    v = c['colors']; n = len(v); cols = n if n <= 3 else 2
    rows = (n + cols - 1) // cols
    cw = 960 // cols; ch = min(760 // rows, 600)
    y0 = 250 + (760 - rows * ch) // 2
    lab = c.get('colors_title') == 'Цвета на выбор'
    out = []
    for k, (img, name, col) in enumerate(v):
        x = 60 + (k % cols) * cw; y = y0 + (k // cols) * ch
        pw = min(cw - 40, 420); ih = ch - (150 if lab else 90)
        out.append(f'<div class="var" style="left:{x}px;top:{y}px;width:{cw}px;height:{ch}px">'
                   f'<div style="position:absolute;left:50%;transform:translateX(-50%);bottom:{84 if lab else 24}px;width:{pw}px;height:36px;border-radius:50%;background:radial-gradient(closest-side,rgba(90,50,20,.35),transparent)"></div>'
                   f'<img class="prod" src="{SC}{img}.png" style="max-width:{pw}px;max-height:{ih}px;bottom:{96 if lab else 36}px;filter:drop-shadow(0 14px 14px rgba(70,35,15,.3))">'
                   + (f'<div style="position:absolute;bottom:20px;left:0;right:0"><span class="lab"><span class="dot" style="background:{col}"></span>{html.escape(name)}</span></div>' if lab else '') + '</div>')
    return f"""<div class="s">{BR}
<h1 class="title" style="top:140px;text-align:center">{html.escape(c['colors_title'])}</h1>
{''.join(out)}</div>"""
def feats(c):
    img = c['goods'][1] if len(c['goods']) > 1 else (c['goods'][0] if c['goods'] else None)
    left = (f'<div class="glow" style="width:620px;height:620px;top:330px;left:0"></div>'
            f'<div class="pod" style="left:290px;width:420px;top:860px;height:85px"><div class="side" style="top:35px;height:50px"></div><div class="top" style="height:70px"></div></div>'
            f'<img class="prod" src="{SC}{img}.png" style="left:290px;max-width:440px;max-height:520px;bottom:{1080-860-46}px">') if img else \
           f'<div class="photo" style="inset:300px 580px 120px 60px;border-width:6px;background-image:url(\'{PI}{c["keys"][0]}.webp\')"></div>'
    fs = c['feats'][:4]
    return f"""<div class="s">{BR}
<h1 class="title" style="font-size:{52 if len(c['name'])<34 else 42}px;top:140px">{html.escape(c['name'])}<div class="sub">{html.escape(c.get('sub',''))}</div></h1>
{left}
<div class="feat" style="top:{max(300 if len(c['name'])<34 else 330, 610 - len(fs) * 62)}px">{''.join(f'<div class="f"><i>{i}</i><div><b>{html.escape(b)}</b><span>{html.escape(s)}</span></div></div>' for i,b,s in fs)}</div>
</div>"""
def items(c):
    its = c['items'][:6]
    return f"""<div class="s">{BR}
<h1 class="title" style="top:140px;font-size:54px">В наборе<div class="sub">{html.escape(c['name'])}</div></h1>
<div class="feat" style="left:60px;right:60px;width:auto;top:300px;gap:16px">{''.join(f'<div class="f" style="padding:16px 22px"><i style="width:52px;height:52px;font-size:24px">{k+1}</i><div><span style="margin:0">{html.escape(x)}</span></div></div>' for k,x in enumerate(its))}</div></div>"""
def photo(c, key):
    return f"""<div class="s">{BR}
<div class="photo" style="background-image:url('{PI}{key}.webp')"></div>
<div class="bottom" style="text-align:center;bottom:52px"><span class="chip gold" style="font-size:28px">📷 Живое фото товара</span></div></div>"""
def why(c):
    items = [("📦", "Бережно упакуем", "каждый заказ — в надёжной упаковке"),
             ("🚚", "Отправим по России", "почтой или транспортной компанией"),
             ("💬", "Ответим быстро", "заказ в Telegram и WhatsApp"),
             ("⭐", "Отзывы покупателей", "читайте на нашем сайте")]
    return f"""<div class="s dark">
<div class="brand"><img src="{LOGO}"><b>Napominanie<br>Shop</b></div>
<h1 class="title" style="color:#fff;font-size:60px;top:150px">Почему заказывают <span style="color:#f3d58f">у нас</span></h1>
<div class="why">{''.join(f'<div class="w"><i>{i}</i><b>{b}</b><span>{s}</span></div>' for i,b,s in items)}</div>
<div class="bottom" style="text-align:center;bottom:60px;font-size:34px;font-weight:800;color:#f3d58f">napominanie-shop.ru</div></div>"""
def slides(c):
    out = [("1", hero(c))]
    if c.get("colors"): out.append(("2", colors(c)))
    if len(c["items"]) >= 2: out.append(("3", items(c)))
    elif len(c["feats"]) >= 2: out.append(("3", feats(c)))
    if c["goods"]: out.append(("4", photo(c, c["keys"][0])))
    if c.get("dark"):
        out = [(k, b.replace('<div class="s">', '<div class="s dk">', 1) if k != "4" else b) for k, b in out]
    return out
def main(spec, outdir, ids=None):
    C = json.load(open(spec)); os.makedirs(outdir + "/html", exist_ok=True)
    open(f"{outdir}/html/why.html", "w").write(f"<html><head><meta charset=utf-8><style>{CSS}</style></head><body>{why({})}</body></html>")
    for c in C:
        if ids and c["id"] not in ids: continue
        for k, body in slides(c):
            open(f"{outdir}/html/{c['id']}-{k}.html", "w").write(f"<html><head><meta charset=utf-8><style>{CSS}</style></head><body>{body}</body></html>")
main(sys.argv[1], sys.argv[2], [int(x) for x in sys.argv[3:]] or None)
