import json, re, os, numpy as np, cv2
from PIL import Image
from rembg import remove, new_session
S = new_session("isnet-general-use")
R = "/home/user/love-for-Allah/"
P = json.loads(re.search(r"window\.PRODUCTS\s*=\s*(\[.*\]);", open(R + "products.js").read(), re.S).group(1))
stats = json.load(open("cut_stats.json")) if os.path.exists("cut_stats.json") else {}
for p in P:
    for f in p.get("i", []):
        if f.endswith("-s.webp"): continue
        key = os.path.basename(f).rsplit(".", 1)[0]
        if key in stats: continue
        try:
            im = Image.open(R + f).convert("RGB")
            cut = remove(im, session=S, post_process_mask=True)
            a = np.array(cut.getchannel("A")); bw = (a > 40).astype(np.uint8)
            n, lab, st, _ = cv2.connectedComponentsWithStats(bw)
            if n < 2: stats[key] = {"bad": "empty"}; continue
            big = st[1:, cv2.CC_STAT_AREA].max(); keep = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] >= .15 * big]
            m = np.isin(lab, keep); a = np.where(m, a, 0).astype(np.uint8)
            H, W = a.shape; ys, xs = np.where(m); box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
            edges = int(sum((box[0] <= 2, box[1] <= 2, box[2] >= W - 2, box[3] >= H - 2)))
            rgb = np.array(im)[m]; med = [int(x) for x in np.median(rgb, axis=0)]
            cut.putalpha(Image.fromarray(a)); cut.crop(box).save(f"cut/{key}.png")
            stats[key] = {"edges": edges, "cov": round(float(m.mean()), 3), "parts": len(keep), "color": med}
        except Exception as e:
            stats[key] = {"bad": str(e)[:80]}
        print(key, stats[key], flush=True)
        if len(stats) % 25 == 0: json.dump(stats, open("cut_stats.json", "w"))
json.dump(stats, open("cut_stats.json", "w")); print("DONE")
