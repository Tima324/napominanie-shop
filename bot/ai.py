"""Оформление постов поставщиков с помощью ИИ.

1) Бесплатно: Google Gemini — секрет GEMINI_API_KEY (ключ с aistudio.google.com, без карты).
   У бесплатного тарифа есть дневной лимит запросов.
2) Если в секретах есть ANTHROPIC_API_KEY — платно, через Claude (он тогда главнее).
При любой ошибке или исчерпанном лимите бот оформляет посты как раньше — правилами.
Цены ИИ не трогает: их считает бот.
"""
import base64
import json
import re
import os
import urllib.error
import urllib.request

MODEL = "claude-opus-5-5"

SYSTEM = """Ты оформляешь посты для Telegram-канала исламского магазина «Napominanie Shop».
Покупатели — обычные люди (розница), не оптовики. Тебе дают текст поста оптового поставщика
и, если есть, фото товара. Сделай из этого аккуратную карточку товара на русском языке.

Правила:
- title: эмодзи по смыслу + название товара. Обычный регистр, не капсом. Названия книг и наборов
  в «ёлочках», первая буква внутри кавычек заглавная. Имена собственные с заглавной: Аллах, Пророк,
  Господь, Коран, Рамадан, Хадиджа, Мухаммад и т.п. Если на фото видно точное название/автора —
  сверь и используй правильное.
- lines: 2–5 коротких строк для покупателя: только факты из текста или с фото (автор, количество
  страниц, размер, материал, цвета, что входит в набор, для кого) и, по желанию, одна тёплая фраза.
  Строку можно начать подходящим эмодзи. Пустые строки не нужны.
- Ничего не выдумывай: никаких характеристик, которых нет в тексте или на фото.
- Убери всё, что для оптовиков или про поставщика: цены, «опт», «дилеры», «в большом количестве»,
  «в наличии», контакты, ссылки, названия чужих магазинов, артикулы.
- Исправь орфографию, опечатки и капслок. Не пиши знак ﷺ и другие арабские символы — они ломают
  отображение цены; вместо ﷺ ничего не ставь.
- items: если тебе передан список товаров из поста, верни для каждого по порядку полное
  правильное название (без цены), столько же элементов, сколько передано. Иначе — пустой список.
- mismatch: если фото явно не соответствует тексту (другой товар), коротко опиши расхождение;
  иначе пустая строка. При расхождении title и lines всё равно пиши по ТЕКСТУ, фото не используй.
- Склоняй имена правильно («о жизни Хадиджи», а не «Хадиджа»).
- fixes: что ты исправил (коротко, до 3 пунктов), например «опечатка: Прароке → Пророке»."""

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "lines": {"type": "array", "items": {"type": "string"}},
        "items": {"type": "array", "items": {"type": "string"}},
        "mismatch": {"type": "string"},
        "fixes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "lines", "items", "mismatch", "fixes"],
    "additionalProperties": False,
}

_client = None


GEMINI_MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite"]   # по очереди: если нет доступа/кончился лимит
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
LAST_ERROR = [""]


def enabled():
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("GEMINI_API_KEY"))


_GEN = {"Хадиджа": "Хадиджи", "Аиша": "Аиши", "Фатима": "Фатимы", "Марьям": "Марьям", "Сумайя": "Сумайи"}


def _decline(t):
    # «о жизни Хадиджа» → «о жизни Хадиджи» (ИИ иногда не склоняет имена)
    return re.sub(r"(жизни|истории|биографии|судьбы|детства|рода|семьи) (" + "|".join(_GEN) + r")\b",
                  lambda m: m.group(1) + " " + _GEN[m.group(2)], t)


def _check(out, item_names):
    if not isinstance(out, dict) or not str(out.get("title", "")).strip():
        return None
    if isinstance(out.get("lines"), list):
        out["lines"] = [_decline(str(l)) for l in out["lines"]]
    for k, v in (("lines", []), ("items", []), ("fixes", []), ("mismatch", "")):
        if not isinstance(out.get(k), type(v)):
            out[k] = v
    if item_names and len(out["items"]) != len(item_names):
        out["items"] = []
    return out




def _media_type(data):
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _gemini(task, photo, item_names):
    """Бесплатный ИИ: Google Gemini (ключ с aistudio.google.com, бесплатный тариф с дневным лимитом)."""
    parts = [{"text": task}]
    mt = _media_type(photo) if photo and len(photo) < 4_000_000 else None
    if mt:
        parts.append({"inline_data": {"mime_type": mt, "data": base64.standard_b64encode(photo).decode()}})
    body = {"systemInstruction": {"parts": [{"text": SYSTEM}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json",
                                 "responseSchema": {
                                     "type": "OBJECT",
                                     "properties": {"title": {"type": "STRING"},
                                                    "lines": {"type": "ARRAY", "items": {"type": "STRING"}},
                                                    "items": {"type": "ARRAY", "items": {"type": "STRING"}},
                                                    "mismatch": {"type": "STRING"},
                                                    "fixes": {"type": "ARRAY", "items": {"type": "STRING"}}},
                                     "required": ["title", "lines", "items", "mismatch", "fixes"]}}}
    for model in GEMINI_MODELS:
        req = urllib.request.Request(GEMINI_URL.format(model), data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json",
                                              "x-goog-api-key": os.environ["GEMINI_API_KEY"].strip().strip("\"'")})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            txt = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
            return _check(json.loads(txt[txt.find("{"):txt.rfind("}") + 1]), item_names)
        except urllib.error.HTTPError as e:
            LAST_ERROR[0] = f"{model}: HTTP {e.code} {e.read()[:300].decode(errors='replace')}"
            if e.code in (404, 429, 500, 503):
                print("ИИ (Gemini):", LAST_ERROR[0][:200])
                continue
            break
        except OSError as e:  # таймаут/сеть — пробуем следующую модель
            LAST_ERROR[0] = f"{model}: {e!r}"
            print("ИИ (Gemini):", LAST_ERROR[0][:200])
            continue
        except (KeyError, IndexError, ValueError) as e:
            LAST_ERROR[0] = f"{model}: {e!r}"
            break
    print("ИИ (Gemini):", LAST_ERROR[0])
    return None


def format_post(text, item_names=None, photo=None):
    """Возвращает {"title", "lines", "items", "mismatch", "fixes"} или None, если ИИ недоступен."""
    global _client
    if not enabled():
        return None
    task = "Текст поставщика:\n<<<\n" + text.strip() + "\n>>>"
    if item_names:
        task += "\n\nТовары из поста (по порядку, верни для них items):\n" + "\n".join(
            f"{i}. {n}" for i, n in enumerate(item_names, 1))
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return _gemini(task, photo, item_names)
    import anthropic
    if _client is None:
        _client = anthropic.Anthropic(timeout=90, max_retries=2)
    content = []
    mt = _media_type(photo) if photo and len(photo) < 4_500_000 else None
    if mt:
        content.append({"type": "image", "source": {"type": "base64", "media_type": mt,
                                                    "data": base64.standard_b64encode(photo).decode()}})
    content.append({"type": "text", "text": task})
    try:
        r = _client.beta.messages.create(
            model=MODEL,
            max_tokens=4000,
            system=SYSTEM,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": content}],
        )
    except anthropic.AuthenticationError:
        print("ИИ: неверный ANTHROPIC_API_KEY")
        return None
    except anthropic.RateLimitError:
        print("ИИ: лимит запросов, оформлю правилами")
        return None
    except anthropic.APIStatusError as e:
        print(f"ИИ: ошибка API {e.status_code}: {e.message}")
        return None
    except anthropic.APIConnectionError:
        print("ИИ: нет связи с API")
        return None
    if r.stop_reason != "end_turn":
        print(f"ИИ: ответ не получен ({r.stop_reason})")
        return None
    raw = next((b.text for b in r.content if b.type == "text"), "")
    try:
        return _check(json.loads(raw), item_names)
    except json.JSONDecodeError:
        return None
