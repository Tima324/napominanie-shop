"""Картинка ежедневного напоминания: светлая тема, цвета канала (золото, бордо, чёрный, белый)."""
import io, random, os
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops

HERE = os.path.dirname(os.path.abspath(__file__))
FP = lambda n: os.path.join(HERE, 'fonts', n)
W, H = 1080, 1350

THEMES = {
    # bg top, bg bottom, body text, source, frame/accent, head style
    'bordo': dict(bg=((92, 16, 32), (40, 6, 14)), body=(250, 244, 236), src=(226, 196, 130), accent='gold', head='gold', band=None),
    'black': dict(bg=((20, 18, 18), (6, 6, 6)), body=(250, 246, 240), src=(214, 182, 112), accent='gold', head='gold', band=(110, 20, 38)),
    'light': dict(bg=((251, 247, 240), (240, 232, 220)), body=(24, 20, 20), src=(140, 26, 46), accent='gold', head='bordo', band=None),
}
GOLD_STOPS = [(0, (250, 232, 170)), (.35, (214, 172, 84)), (.55, (150, 108, 40)), (.75, (232, 200, 120)), (1, (176, 132, 56))]
BORDO = (128, 20, 40)


def font(name, size, var=None):
    f = ImageFont.truetype(FP(name), size)
    if var:
        f.set_variation_by_name(var)
    return f


def vgrad(w, h, stops):
    g = Image.new('RGB', (1, 256))
    for y in range(256):
        u = y / 255
        for (a, ca), (b, cb) in zip(stops, stops[1:]):
            if a <= u <= b:
                k = (u - a) / (b - a)
                g.putpixel((0, y), tuple(int(ca[i] + (cb[i] - ca[i]) * k) for i in range(3)))
                break
    return g.resize((w, h), Image.BICUBIC)


def gold(w, h):
    return vgrad(w, h, GOLD_STOPS)


def wrap(d, text, f, maxw):
    lines, cur = [], ''
    for w in text.split():
        t = (cur + ' ' + w).strip()
        if d.textlength(t, font=f) <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def balanced(d, text, f, maxw):
    """Перенос без «висячего» последнего слова: строки примерно одной длины."""
    best = wrap(d, text, f, maxw)
    n, w = len(best), maxw
    while w > maxw * .6:
        w -= 10
        t = wrap(d, text, f, w)
        if len(t) > n:
            break
        best = t
    return best


def grunge(size, seed, strength=1.0):
    rnd = random.Random(seed)
    m = Image.new('L', size, 255)
    d = ImageDraw.Draw(m)
    for _ in range(int(size[0] * size[1] / 300 * strength)):
        x, y = rnd.randrange(size[0]), rnd.randrange(size[1])
        r = rnd.choice([1, 1, 2, 2, 3])
        d.ellipse((x - r, y - r, x + r, y + r), fill=rnd.randint(0, 130))
    return m.filter(ImageFilter.GaussianBlur(.6))


def text_mask(text, f, skew=0.0, seed=1, wear=0.0):
    tmp = ImageDraw.Draw(Image.new('L', (4, 4)))
    l, t, r, b = tmp.textbbox((0, 0), text, font=f)
    asc, desc = f.getmetrics()
    w, h = r - l + 40, int((asc + desc) * .92)
    m = Image.new('L', (w, h), 0)
    ImageDraw.Draw(m).text((20 - l, h // 2), text, font=f, fill=255, anchor='lm')
    if wear:
        g = grunge(m.size, seed).point(lambda v: int(255 - (255 - v) * wear))
        m = ImageChops.multiply(m, g)
    if skew:
        m = m.transform((w + int(h * skew), h), Image.AFFINE, (1, skew, -h * skew, 0, 1, 0), Image.BICUBIC)
    return m


def paint(mask, fill):
    """fill: RGB tuple or 'gold'."""
    src = gold(*mask.size) if fill == 'gold' else Image.new('RGB', mask.size, fill)
    out = src.convert('RGBA')
    out.putalpha(mask)
    return out


def frame(d, col, inset=46):
    d.rectangle((inset, inset, W - inset, H - inset), outline=col, width=2)
    d.rectangle((inset + 10, inset + 10, W - inset - 10, H - inset - 10), outline=col + (90,), width=1)
    for cx, cy in [(inset, inset), (W - inset, inset), (inset, H - inset), (W - inset, H - inset)]:
        s = 11
        d.polygon([(cx, cy - s), (cx + s, cy), (cx, cy + s), (cx - s, cy)], fill=col)


def render(q, theme='light', seed=1):
    """Возвращает JPEG-картинку (bytes)."""
    th = THEMES[theme]
    img = vgrad(W, H, [(0, th['bg'][0]), (1, th['bg'][1])]).convert('RGBA')
    # grain
    n = Image.effect_noise((W, H), 22).convert('L').point(lambda v: max(0, min(255, (v - 128) * 2 + 128)))
    grain = Image.new('RGBA', (W, H), (255, 255, 255, 0))
    grain.putalpha(n.point(lambda v: 10 if v > 150 else 0))
    img.alpha_composite(grain)
    # signature watermark: huge faint تذكير
    wm = Image.new('L', (W, H), 0)
    ImageDraw.Draw(wm).text((W // 2, H // 2 + 20), 'تذكير', font=font('ScheherazadeNew-Bold.ttf', 520), fill=255, anchor='mm', direction='rtl', language='ar')
    wmc = paint(wm.point(lambda v: v * (16 if theme != 'light' else 22) // 255), 'gold')
    img.alpha_composite(wmc)

    d = ImageDraw.Draw(img, 'RGBA')
    goldc = (214, 176, 96)
    frame(d, goldc)

    maxw = 860
    head = q['head'].upper()
    hs = 150
    hf = font('Oswald.ttf', hs, b'Bold')
    while d.textlength(head, font=hf) > maxw and hs > 96:
        hs -= 4
        hf = font('Oswald.ttf', hs, b'Bold')
    heads = [head] if d.textlength(head, font=hf) <= maxw else wrap(d, head, hf, maxw)

    bs = 48
    bf = font('Oswald.ttf', bs, b'Medium')
    body = balanced(d, q['body'].upper(), bf, maxw - 20)
    while len(body) > 6 and bs > 34:
        bs -= 2
        bf = font('Oswald.ttf', bs, b'Medium')
        body = balanced(d, q['body'].upper(), bf, maxw - 20)

    hcol = 'gold' if th['head'] == 'gold' else BORDO
    hl = [paint(text_mask(h, hf, .12, seed + i, wear=.85), hcol) for i, h in enumerate(heads)]
    bl = [paint(text_mask(l, bf, .10, seed + 40 + i, wear=.0), th['body']) for i, l in enumerate(body)]
    sf = font('Cormorant.ttf', 38, b'SemiBold')
    nf = font('Montserrat.ttf', 17, b'SemiBold')

    hgap = -int(hs * .08)
    total = sum(l.height + hgap for l in hl) + 40 + sum(l.height for l in bl) + 34 + 50
    y = (H - total) // 2 - 10
    if th['band']:
        bh = sum(l.height + hgap for l in hl) + 30
        d.polygon([(70, y - 10), (W - 70, y - 22), (W - 90, y + bh - 6), (90, y + bh + 6)], fill=th['band'] + (255,))
    for l in hl:
        img.alpha_composite(l, ((W - l.width) // 2, y))
        y += l.height + hgap
    y += 26
    # gold divider with diamond
    d.line((W // 2 - 110, y, W // 2 - 16, y), fill=goldc, width=2)
    d.line((W // 2 + 16, y, W // 2 + 110, y), fill=goldc, width=2)
    d.polygon([(W // 2, y - 7), (W // 2 + 7, y), (W // 2, y + 7), (W // 2 - 7, y)], fill=goldc)
    y += 26
    for l in bl:
        img.alpha_composite(l, ((W - l.width) // 2, y))
        y += l.height
    y += 30
    if q.get('source'):
        d.text((W // 2, y), q['source'], font=sf, fill=th['src'], anchor='mt')
    # tiny channel name, bottom inside frame
    d.text((W // 2, H - 92), 'N A P O M I N A N I E', font=nf, fill=goldc + (200,), anchor='mm')
    buf = io.BytesIO()
    img.convert('RGB').save(buf, 'JPEG', quality=93)
    return buf.getvalue()


