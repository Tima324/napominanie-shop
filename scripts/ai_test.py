"""Проверка ИИ-оформления: python scripts/ai_test.py (в GitHub Actions)."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bot"))
import ai
T1 = ("📚 КНИГА «МАТЬ ВЕРУЮЩИХ ХАДИДЖА»\n\nОптовая цена — 420 ₽\nРозничная цена — 500 ₽\n\n❤️ Дорогие клиенты, книга уже В НАЛИЧИИ "
      "и в БОЛЬШОМ КОЛИЧЕСТВЕ!\n\nНе упустите возможность пополнить свои книжные полки этой прекрасной книгой.\n\n🔥 ДИЛЕРЫ, ВАШ ВЫХОД!")
T2 = "ПОЧЕМУ НАС\nПОСТИГАЮТ ИСПЫТАНИЯ! 450₽\n\nДетям о Прароке Мухаммаде да благословит его Аллах и приветствует. 550₽\n\nДЕТЯМ\nО КНИГЕ\nИХ ГОСПОДА 350₽"
k = os.environ.get("GEMINI_API_KEY", "").strip().strip("\"'")
print(f"::notice::Ключ Gemini: длина {len(k)}, начинается с AIza: {'да' if k.startswith('AIza') else 'нет'}, "
      f"пробелы внутри: {'да' if any(c.isspace() for c in k) else 'нет'} (обычно длина 39)")
photo = open(os.path.join(os.path.dirname(__file__), "..", "img/promo/skmei/3.jpg"), "rb").read()
for t, items, ph in ((T1, None, None), (T2, ["Почему нас постигают испытания!", "Детям о Пророке Мухаммаде да благословит его Аллах и приветствует", "Детям о книге их Господа"], None), (T1, None, photo)):
    r = ai.format_post(t, items, ph)
    msg = json.dumps(r, ensure_ascii=False) if r else "ОШИБКА: " + ai.LAST_ERROR[0]
    print("::notice::" + msg.replace("\n", " "))
if not ai.enabled():
    print("::warning::Нет ключа GEMINI_API_KEY (или ANTHROPIC_API_KEY) в секретах репозитория")
