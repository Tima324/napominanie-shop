"""Забрать фото постов канала магазина напрямую через бота и обновить их на сайте.

Нужно, когда фото в посте заменили: веб-версия t.me/s их иногда не показывает,
и обычное обновление каталога оставляет на сайте старые картинки.

  python scripts/sync_photos.py 4674 4677 4684 --remove 4687

Бот пересылает пост владельцу (без звука), берёт из пересылки фото и сразу
удаляет пересланное сообщение. Нужны BOT_TOKEN и bot/state.json (id владельца).
"""
import glob
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
import update_catalog as u  # noqa: E402

_raw = re.sub(r"\s+", "", os.environ.get("BOT_TOKEN", ""))
_m = re.search(r"\d{6,12}:[A-Za-z0-9_-]{35}", _raw)   # как в боте: токен даже с лишними символами
TOKEN = _m.group(0) if _m else _raw
ROOT = u.ROOT
CHANNEL = "@" + u.CHANNEL


def api(method, **params):
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{method}",
                                 data=json.dumps(params).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        data = json.loads(e.read() or b"{}")
    if not data.get("ok"):
        raise RuntimeError(f"{method}: {data.get('description')}")
    return data["result"]


def owner_id():
    with open(os.path.join(ROOT, "bot", "state.json"), encoding="utf-8") as f:
        return json.load(f)["owner"]


def post_photos(owner, pid):
    """Фото поста pid и следующих сообщений того же альбома. Возвращает (ссылки на файлы, текст)."""
    # У пересланных сообщений нет признака альбома, поэтому альбомом считаем следующие
    # фото без подписи, опубликованные в ту же секунду, что и сам пост.
    urls, text, when = [], "", None
    for mid in range(pid, pid + 10):
        try:
            m = api("forwardMessage", chat_id=owner, from_chat_id=CHANNEL, message_id=mid, disable_notification=True)
        except RuntimeError:
            if mid == pid:
                return None, ""
            continue  # удалённое сообщение внутри альбома — смотрим дальше
        try:
            api("deleteMessage", chat_id=owner, message_id=m["message_id"])
        except RuntimeError:
            pass
        date = (m.get("forward_origin") or {}).get("date") or m.get("forward_date")
        if mid == pid:
            text, when = m.get("caption") or m.get("text") or "", date
        elif not m.get("photo") or m.get("caption") or m.get("text") or abs((date or 0) - (when or 0)) > 2:
            break
        if m.get("photo"):
            f = api("getFile", file_id=m["photo"][-1]["file_id"])
            urls.append(f"https://api.telegram.org/file/bot{TOKEN}/{f['file_path']}")
        time.sleep(0.3)
    return urls, text


def main():
    args = sys.argv[1:]
    remove = set()
    if "--remove" in args:
        i = args.index("--remove")
        remove = {int(x) for x in args[i + 1:]}
        args = args[:i]
    ids = [int(x) for x in args]
    owner = owner_id()
    cats, prods = u.load_data()
    by_id = {p["id"]: p for p in prods}
    for pid in remove:
        if by_id.pop(pid, None):
            for f in glob.glob(os.path.join(ROOT, "img", "p", f"{pid}-*.webp")):
                os.remove(f)
            print(f"  - {pid} убран с сайта")
    for pid in ids:
        urls, text = post_photos(owner, pid)
        if urls is None:
            print(f"  ! пост {pid} не найден в канале")
            continue
        if not urls:
            print(f"  ! в посте {pid} нет фото")
            continue
        for f in glob.glob(os.path.join(ROOT, "img", "p", f"{pid}-*.webp")):
            os.remove(f)
        photos = u.save_photos(pid, urls)
        item = by_id.get(pid)
        if item:
            item["i"] = photos
            print(f"  ~ {pid} {item['t']}: фото обновлены ({len(photos)})")
            continue
        pr = u.prices(text)
        title = u.make_title(text)
        if not (pr and title):
            print(f"  ! {pid}: нет цены или названия, на сайт не добавляю")
            continue
        c = u.category(title, text)
        by_id[pid] = {"id": pid, "t": title, "d": text, "p": min(pr), "m": len(set(pr)) > 1, "c": c, "i": photos,
                      "dt": time.strftime("%Y-%m-%d")}
        print(f"  + {pid} [{c}] {title} — {min(pr)} ₽, фото: {len(photos)}")
    u.save_data(cats, sorted(by_id.values(), key=lambda x: -x["id"]))


if __name__ == "__main__":
    main()
