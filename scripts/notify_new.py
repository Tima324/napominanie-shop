"""Рассылает push-уведомления о новых товарах.
Аргумент: файл со списком id товаров, которые были в каталоге ДО обновления."""
import json, os, sys, urllib.request
from pywebpush import webpush, WebPushException

DB = "https://napominanie-shop-default-rtdb.europe-west1.firebasedatabase.app"
SITE = "https://napominanie-shop.ru"
SECRET = os.environ.get("FIREBASE_SECRET")
if not SECRET:
    sys.exit("нет FIREBASE_SECRET — пропускаю")

def fb(method, path, data=None):
    r = urllib.request.Request(f"{DB}/{path}.json?auth={SECRET}", method=method,
                               data=None if data is None else json.dumps(data).encode())
    with urllib.request.urlopen(r, timeout=30) as f:
        return json.loads(f.read().decode() or "null")

def products():
    s = open("products.js", encoding="utf-8").read()
    a = s.index("window.PRODUCTS = ") + len("window.PRODUCTS = ")
    return json.loads(s[a:s.rindex("]") + 1])

if sys.argv[1] == "--test":
    P = products(); old = {str(p["id"]) for p in P[1:]}
else:
    old = set(open(sys.argv[1]).read().split())
new = [p for p in products() if str(p["id"]) not in old]
if not old or not new:
    sys.exit(f"новых товаров для уведомления нет ({len(new)})")

def price(p):
    return ("от " if p.get("m") else "") + f"{p['p']:,}".replace(",", " ") + " ₽" if p.get("p") else ""

if len(new) == 1:
    p = new[0]
    msg = {"title": "Новинка в Napominanie Shop 🤍", "body": f"{p['t']} — {price(p)}".strip(" —"),
           "url": f"/tovar/{p['id']}.html", "image": f"{SITE}/{p['i'][0]}" if p.get("i") else None, "tag": f"p{p['id']}"}
else:
    names = ", ".join(p["t"] for p in new[:3]) + ("…" if len(new) > 3 else "")
    msg = {"title": f"Новинки в Napominanie Shop: {len(new)} 🤍", "body": names, "url": "/#catalog",
           "image": f"{SITE}/{new[0]['i'][0]}" if new[0].get("i") else None, "tag": "new"}

keys = fb("GET", "push/vapid")
subs = fb("GET", "subs") or {}
ok = gone = err = 0
for sid, s in subs.items():
    try:
        webpush({"endpoint": s["endpoint"], "keys": s["keys"]}, json.dumps(msg, ensure_ascii=False),
                vapid_private_key=keys["private"], vapid_claims={"sub": "https://napominanie-shop.ru"}, ttl=86400)
        ok += 1
    except WebPushException as e:
        code = getattr(e.response, "status_code", None)
        if code in (404, 410):
            fb("DELETE", f"subs/{sid}"); gone += 1
        else:
            err += 1; print("ошибка", code, str(e)[:200])
print(f"Уведомление «{msg['title']}»: отправлено {ok}, удалено старых {gone}, ошибок {err}")
