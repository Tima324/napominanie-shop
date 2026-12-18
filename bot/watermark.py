"""Убирает водяные знаки поставщиков (их логотипы) с фото.

Логотипы-образцы лежат в bot/wm/*.png. Ищем каждый на фото в разных масштабах;
если нашли — закрашиваем это место по окружающему фону (inpaint).
"""
import glob
import os

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
THRESH = 0.75          # насколько похоже должно быть, чтобы считать, что это логотип
_TPL = None


def _templates():
    global _TPL
    if _TPL is None:
        _TPL = []
        for f in sorted(glob.glob(os.path.join(HERE, "wm", "*.png"))):
            t = cv2.imread(f, cv2.IMREAD_COLOR)
            if t is not None:
                _TPL.append((os.path.basename(f), t))
    return _TPL


def find(img):
    """Список найденных логотипов: (имя, x, y, w, h, похожесть)."""
    H, W = img.shape[:2]
    found = []
    for name, tpl in _templates():
        th, tw = tpl.shape[:2]
        best = None
        for frac in np.geomspace(0.05, 0.40, 28):       # ширина логотипа = 5…40% ширины фото
            w = int(W * frac)
            h = int(th * w / tw)
            if w < 24 or h < 12 or w >= W or h >= H:
                continue
            t = cv2.resize(tpl, (w, h), interpolation=cv2.INTER_AREA)
            r = cv2.matchTemplate(img, t, cv2.TM_CCOEFF_NORMED)
            _, mx, _, loc = cv2.minMaxLoc(r)
            if best is None or mx > best[5]:
                best = (name, loc[0], loc[1], w, h, mx)
        if best and best[5] >= THRESH:
            found.append(best)
    return found


def _mask(img, x, y, w, h):
    """Маска логотипа вместе с его белой обводкой (с запасом)."""
    H, W = img.shape[:2]
    pad = max(4, int(0.18 * max(w, h)))
    x0, y0, x1, y1 = max(0, x - pad), max(0, y - pad), min(W, x + w + pad), min(H, y + h + pad)
    m = np.zeros((H, W), np.uint8)
    # всё, что сильно отличается от фона вокруг, внутри расширенной рамки
    box = img[y0:y1, x0:x1].astype(np.int16)
    ring = np.concatenate([box[:3].reshape(-1, 3), box[-3:].reshape(-1, 3),
                           box[:, :3].reshape(-1, 3), box[:, -3:].reshape(-1, 3)])
    bg = np.median(ring, axis=0)
    diff = np.abs(box - bg).sum(axis=2) > 60
    sub = np.zeros(diff.shape, np.uint8)
    sub[diff] = 255
    sub[y - y0:y - y0 + h, x - x0:x - x0 + w] = 255             # сам логотип — целиком
    sub = cv2.morphologyEx(sub, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    # оставляем только то, что связано с логотипом (а не соседние предметы)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(sub)
    core = set(np.unique(lab[y - y0:y - y0 + h, x - x0:x - x0 + w])) - {0}
    sub = np.isin(lab, list(core)).astype(np.uint8) * 255
    sub = cv2.dilate(sub, np.ones((7, 7), np.uint8))
    m[y0:y1, x0:x1] = sub
    return m


def clean(data):
    """Байты JPEG → (новые байты, сколько логотипов убрано). Если ничего не нашли — те же байты."""
    try:
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return data, 0
        hits = find(img)
        if not hits:
            return data, 0
        mask = np.zeros(img.shape[:2], np.uint8)
        for _, x, y, w, h, _ in hits:
            mask |= _mask(img, x, y, w, h)
        r = max(5, int(0.02 * max(img.shape[:2])))
        out = cv2.inpaint(img, mask, r, cv2.INPAINT_TELEA)
        ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 93])
        return (buf.tobytes(), len(hits)) if ok else (data, 0)
    except Exception as ex:          # никогда не ломаем черновик из-за этого
        print("watermark:", ex)
        return data, 0
