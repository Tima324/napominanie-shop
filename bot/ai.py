"""Оформление постов поставщиков с помощью ИИ.

1) Бесплатно: GitHub Models (модели OpenAI GPT) — работает прямо в GitHub Actions по встроенному
   GITHUB_TOKEN (в bot.yml нужно permissions: models: read). Есть дневной лимит запросов.
2) Если в секретах есть ANTHROPIC_API_KEY — платно, через Claude.
При любой ошибке или исчерпанном лимите бот оформляет посты как раньше — правилами.
Цены ИИ не трогает: их считает бот.
"""
import base64
import json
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
  иначе пустая строка.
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


GH_URL = "https://models.github.ai/inference/chat/completions"
GH_MODELS = ["openai/gpt-4.1", "openai/gpt-4.1-mini"]   # вторая — если у первой кончился дневной лимит
LAST_ERROR = [""]


def enabled():
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("GH_MODELS_TOKEN"))


def _check(out, item_names):
    if not isinstance(out, dict) or not str(out.get("title", "")).strip():
        return None
    for k, v in (("lines", []), ("items", []), ("fixes", []), ("mismatch", "")):
        if not isinstance(out.get(k), type(v)):
            out[k] = v
    if item_names and len(out["items"]) != len(item_names):
        out["items"] = []
    return out


def _github(task, photo, item_names):
    """Бесплатный вызов GitHub Models (OpenAI-совместимый API)."""
    content = [{"type": "text", "text": task}]
    mt = _media_type(photo) if photo and len(photo) < 3_000_000 else None
    if mt:
        content.append({"type": "image_url", "image_url": {
            "url": f"data:{mt};base64," + base64.standard_b64encode(photo).decode(), "detail": "low"}})
    for model in GH_MODELS:
        body = {"model": model, "temperature": 0.3,
                "messages": [{"role": "system", "content": SYSTEM + "\nОтветь только JSON с полями: title (строка), "
                              "lines (массив строк), items (массив строк), mismatch (строка), fixes (массив строк)."},
                             {"role": "user", "content": content}],
                "response_format": {"type": "json_object"}}
        req = urllib.request.Request(GH_URL, data=json.dumps(body).encode(), method="POST", headers={
            "Authorization": "Bearer " + os.environ["GH_MODELS_TOKEN"], "Content-Type": "application/json",
            "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                raw = r.read()
            LAST_ERROR[0] = f"{model}: ответ {raw[:300].decode(errors='replace')}"
            data = json.loads(raw)
            txt = data["choices"][0]["message"]["content"].strip()
            txt = txt[txt.find("{"):txt.rfind("}") + 1]     # на случай ```json … ```
            return _check(json.loads(txt), item_names)
        except urllib.error.HTTPError as e:
            LAST_ERROR[0] = f"{model}: HTTP {e.code} {e.read()[:300].decode(errors='replace')}"
            print("ИИ (GitHub Models):", LAST_ERROR[0])
            if e.code in (429, 413, 400) and model != GH_MODELS[-1]:
                continue
            return None
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError) as e:
            LAST_ERROR[0] = f"{LAST_ERROR[0]} | {e}"
            print("ИИ (GitHub Models):", LAST_ERROR[0])
            return None
    return None


def _media_type(data):
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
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
        return _github(task, photo, item_names)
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
