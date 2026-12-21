"""Приводит в порядок названия и тексты поставщиков.

- НАЗВАНИЯ КАПСОМ → «Как в предложении», имена собственные (Аллах, Пророк, Коран…) — с большой буквы;
- осторожно исправляет опечатки: только если слова нет в словаре (pymorphy3) и есть ровно
  один вариант, отличающийся одной гласной («Прароке» → «Пророке»). Исламские слова не трогаем.
Если словаря нет — просто ничего не исправляет.
"""
import re

try:
    import pymorphy3
    _M = pymorphy3.MorphAnalyzer()
except Exception:  # noqa: BLE001
    _M = None

VOWELS = "аеёиоуыэюя"
# слова, которых нет в словаре, но они правильные
KEEP = {
    "мисвак", "мисвака", "мисваки", "арафатка", "арафатки", "арафатку", "тасбих", "тасбиха", "тасбихи", "никаб", "никабы",
    "хиджаб", "хиджабы", "химар", "химары", "джилбаб", "ассаляму", "алейкум", "бисмиллях", "иншаАллах", "иншаллах",
    "машаллах", "субханаллах", "альхамдулиллях", "зикра", "зикр", "азкары", "азкаров", "дуа", "сира", "тафсир", "тафсира",
    "таухид", "таухида", "акида", "акыда", "фикх", "фикха", "джаннат", "джанна", "намазлык", "намазлыки", "сиджжада",
    "бахур", "бахура", "уд", "мубарак", "карим", "курбан", "ураза", "сухур", "ифтар", "ифтара", "закят", "умра", "умры",
    "хадж", "хаджа", "мусхаф", "мусхафа", "таджвид", "таджвида", "аят", "аятов", "сура", "суры", "сур", "тюбетейка",
}
PROPER = ("аллах", "пророк", "посланник", "господ", "всевышн", "милостив", "милосерд", "мухаммад", "мухаммед", "коран", "рамадан", "мекк", "медин", "кааб",
          "ибрахим", "иса", "муса", "нух", "юсуф", "адам", "хадиджа", "аиш", "фатим", "абу", "ибн")


def _known(w):
    return any(p.is_known for p in _M.parse(w))


def _fix_word(w):
    lw = w.lower().replace("ё", "е")
    if _M is None or len(lw) < 6 or lw in KEEP or _known(lw):
        return w
    cands = set()
    for i, ch in enumerate(lw):
        if ch in VOWELS:
            for v in VOWELS:
                if v != ch:
                    x = lw[:i] + v + lw[i + 1:]
                    if _known(x):
                        cands.add(x)
    if len(cands) != 1:
        return w
    x = cands.pop()
    if w.isupper():
        return x.upper()
    if w[:1].isupper():
        return x[:1].upper() + x[1:]
    return x


def fix_spelling(text):
    return re.sub(r"[А-Яа-яЁё]{6,}", lambda m: _fix_word(m.group(0)), text)


def _proper(text):
    def up(m):
        w = m.group(0)
        return w[:1].upper() + w[1:] if w.lower().startswith(PROPER) else w
    return re.sub(r"[А-Яа-яЁё]+", up, text)


def is_caps(s):
    letters = re.sub(r"[^A-Za-zА-Яа-яЁё]", "", s)
    return len(letters) >= 4 and sum(c.isupper() for c in letters) / len(letters) > 0.6


def sentence_case(s):
    """«ДЕТЯМ и взрослым О МОЛЬБЕ» → «Детям и взрослым о мольбе». Латиницу (бренды) не трогаем."""
    caps = is_caps(s)
    if not caps and not re.search(r"[А-ЯЁ]{3,}", s):
        return s
    s = re.sub(r"[А-Яа-яЁё]+", lambda m: m.group(0).lower() if caps or m.group(0).isupper()
               else m.group(0), s)
    s = _proper(s)
    s = re.sub(r"«([а-яё])", lambda m: "«" + m.group(1).upper(), s)   # «мать верующих…» → «Мать верующих…»
    i = next((k for k, c in enumerate(s) if c.isalnum()), None)   # «12 прав…» — цифру не трогаем
    return s if i is None else s[:i] + s[i].upper() + s[i + 1:]


def tidy_name(s):
    s = re.sub(r"\s{2,}", " ", s).strip(" \t-–—•:|,.")
    s = sentence_case(fix_spelling(s))
    return s[:1].upper() + s[1:]
