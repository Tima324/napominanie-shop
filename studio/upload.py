"""Загружает файлы из tmp_post/ в Telegram (через чат владельца, сообщение сразу удаляется)
и печатает file_id для bot/plan.json. Запускается только во временной ветке tmp-post."""
import glob, json, os, re, sys, time, urllib.error, urllib.request, uuid
raw = re.sub(r"\s+", "", os.environ["BOT_TOKEN"]); m = re.search(r"\d{6,12}:[A-Za-z0-9_-]{35}", raw)
tok = m.group(0) if m else raw
chat = json.load(open("bot/state.json")).get("owner")
def call(method, fields, file=None):
    b = uuid.uuid4().hex; p = []
    for k, v in fields.items():
        p.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    if file:
        k, f = file
        p.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{os.path.basename(f)}\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode() + open(f, "rb").read() + b"\r\n")
    p.append(f"--{b}--\r\n".encode())
    req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/{method}", data=b"".join(p), headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    try: return json.loads(urllib.request.urlopen(req, timeout=170).read())
    except urllib.error.HTTPError as e: return json.loads(e.read())
bad = 0
meta = json.load(open("tmp_post/meta.json")) if os.path.exists("tmp_post/meta.json") else {}
for f in sorted(glob.glob("tmp_post/*.jpg") + glob.glob("tmp_post/*.mp4")):
    n = os.path.basename(f); vid = f.endswith(".mp4")
    fl = {"chat_id": chat, "disable_notification": "true"}
    if vid: fl.update(width=1080, height=1920, supports_streaming="true", duration=meta.get(n, 0))
    r = call("sendVideo" if vid else "sendPhoto", fl, ("video" if vid else "photo", f))
    if not r.get("ok"): print("FAIL", n, r.get("description")); bad += 1; continue
    x = r["result"]; print("FILE", n, x["video"]["file_id"] if vid else x["photo"][-1]["file_id"])
    call("deleteMessage", {"chat_id": chat, "message_id": x["message_id"]}); time.sleep(1.2)
sys.exit(1 if bad else 0)
