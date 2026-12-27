#!/usr/bin/env python3
"""Скачать нашиды из канала @Napominanie_Nasheed (у канала закрыт веб-просмотр).
Бот пересылает каждое сообщение канала владельцу (без звука) и сразу удаляет пересланное,
берёт из него аудио/видео, скачивает файл и кладёт в nasheeds/ + список list.json (выгружается как artifact)."""
import json, os, re, sys, time, urllib.request, urllib.error

_raw = re.sub(r"\s+", "", os.environ.get("BOT_TOKEN", ""))
_m = re.search(r"\d{6,12}:[A-Za-z0-9_-]{35}", _raw)
TOKEN = _m.group(0) if _m else _raw
CH = "@Napominanie_Nasheed"
OUT = "nasheeds"
os.makedirs(OUT, exist_ok=True)


def api(method, **p):
    for k in range(5):
        req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{method}", data=json.dumps(p).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            d = json.loads(e.read() or b"{}")
            if e.code == 429:
                time.sleep(d.get("parameters", {}).get("retry_after", 5) + 1)
                continue
            return d
        except OSError:
            time.sleep(3 * (k + 1))
    return {"ok": False, "description": "network"}


def download(url, path):
    for k in range(5):
        try:
            urllib.request.urlretrieve(url, path)
            return True
        except OSError:
            time.sleep(3 * (k + 1))
    return False


owner = json.load(open("bot/state.json", encoding="utf-8")).get("owner")
if not owner:
    sys.exit("нет владельца в state.json")
chat = api("getChat", chat_id=CH)
print("::notice::getChat:", json.dumps({k: chat.get("result", {}).get(k) for k in ("title", "has_protected_content")} if chat.get("ok") else chat, ensure_ascii=False))
items, miss = [], 0
IDS = [int(x) for x in os.environ.get('IDS', '').split()]
for mid in (IDS or range(1, int(os.environ.get('LAST', '400')) + 1)):
    r = api("forwardMessage", chat_id=owner, from_chat_id=CH, message_id=mid, disable_notification=True)
    if not r.get("ok"):
        d = r.get("description", "")
        if "can't be forwarded" in d.lower():
            prot = locals().get("prot", 0) + 1
            if prot in (1, 10, 50):
                print(f"::notice::{mid}: нельзя переслать ({prot})")
        if mid <= 5:
            print(f"::notice::forward {mid}: {d}")
        if d == "network":
            continue
        miss += 1
        if miss > 400:
            break
        continue
    miss = 0
    m = r["result"]
    api("deleteMessage", chat_id=owner, message_id=m["message_id"])
    a = m.get("audio") or m.get("voice") or m.get("video") or m.get("document")
    if not a:
        continue
    kind = "audio" if "audio" in m else ("voice" if "voice" in m else ("video" if "video" in m else "document"))
    it = {"id": mid, "kind": kind, "title": a.get("title") or a.get("file_name") or "", "performer": a.get("performer", ""),
          "duration": a.get("duration"), "size": a.get("file_size"), "caption": (m.get("caption") or "")[:300]}
    if (a.get("file_size") or 0) <= 20 * 1024 * 1024:
        f = api("getFile", file_id=a["file_id"])
        if f.get("ok"):
            ext = os.path.splitext(f["result"]["file_path"])[1] or ".bin"
            path = f"{OUT}/{mid:03d}{ext}"
            if download(f"https://api.telegram.org/file/bot{TOKEN}/{f['result']['file_path']}", path):
                it["file"] = path
    items.append(it)
    time.sleep(0.4)
json.dump(items, open(f"{OUT}/list.json", "w"), ensure_ascii=False, indent=1)
print(f"::notice::нашидов: {len(items)}")
for it in items:
    print(f"::notice::{it['id']} {it['kind']} {it['performer']} — {it['title']} ({it['duration']} c) {it['caption'][:80]}")
