"""Однократная настройка уведомлений.
- создаёт VAPID-ключи (закрытый хранится только в Firebase, в закрытом разделе push/vapid);
- пишет открытый ключ в push.json для сайта;
- добавляет в правила базы раздел subs (подписки: только создание, читать может только бот).
"""
import base64, json, os, re, sys, urllib.request
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization

DB = "https://napominanie-shop-default-rtdb.europe-west1.firebasedatabase.app"
SECRET = os.environ["FIREBASE_SECRET"]

def req(method, path, data=None, raw=False):
    body = None if data is None else (data if raw else json.dumps(data)).encode()
    r = urllib.request.Request(f"{DB}/{path}?auth={SECRET}", data=body, method=method,
                               headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=30) as f:
        t = f.read().decode()
    return t

b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()

keys = json.loads(req("GET", "push/vapid.json"))
if not keys:
    k = ec.generate_private_key(ec.SECP256R1())
    priv = b64(k.private_numbers().private_value.to_bytes(32, "big"))
    pub = b64(k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    keys = {"private": priv, "public": pub}
    req("PUT", "push/vapid.json", keys)
    print("VAPID: созданы новые ключи")
else:
    print("VAPID: ключи уже есть")
open("push.json", "w").write(json.dumps({"vapid": keys["public"]}) + "\n")

rules_txt = req("GET", ".settings/rules.json")
clean = re.sub(r"^\s*//.*$", "", rules_txt, flags=re.M)
rules = json.loads(clean)
r = rules.setdefault("rules", {})
want = {"$sid": {
    ".write": "!data.exists() && newData.exists()",
    ".validate": "newData.hasChildren(['endpoint','keys']) && newData.child('endpoint').isString() && newData.child('endpoint').val().beginsWith('https://') && newData.child('endpoint').val().length < 800"
}}
INC = "newData.isNumber() && ((!data.exists() && newData.val() === 1) || newData.val() === data.val() + 1)"
want_stat = {
    "d": {"$day": {".validate": "$day.matches(/^20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]$/)",
                   "$f": {".write": INC, ".validate": "$f.matches(/^(u|n|app)$/)"}}},
    "s": {"$day": {".validate": "$day.matches(/^20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]$/)",
                   "$k": {".write": INC, ".validate": "$k.matches(/^[a-z]{2,8}$/)"}}},
}
if r.get("stat") != want_stat:
    r["stat"] = want_stat
    r["subs"] = want
    req("PUT", ".settings/rules.json", json.dumps(rules, ensure_ascii=False, indent=2), raw=True)
    print("Правила: добавлен раздел stat")
if r.get("subs") != want:
    r["subs"] = want
    req("PUT", ".settings/rules.json", json.dumps(rules, ensure_ascii=False, indent=2), raw=True)
    print("Правила: добавлен раздел subs")
else:
    print("Правила: раздел subs уже есть")
print("Разделы правил:", ", ".join(r.keys()))
