"""Отметить товары «закончился» (на сайте — кнопка «Предзаказ») или «снова в наличии».

    python scripts/set_stock.py out 4330 4015
    python scripts/set_stock.py in 4330
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from update_catalog import load_data, save_data  # noqa: E402


def main():
    mode, ids = sys.argv[1], {int(x) for x in sys.argv[2:] if x.strip().isdigit()}
    if mode not in ("out", "in") or not ids:
        sys.exit("нужно: out|in и номера постов")
    cats, prods = load_data()
    for p in prods:
        if p["id"] in ids:
            if mode == "out":
                p["o"] = 1
            else:
                p.pop("o", None)
            print(("🔔 закончился: " if mode == "out" else "✅ в наличии: ") + f"{p['id']} {p['t']}")
            ids.discard(p["id"])
    for i in ids:
        print(f"нет на сайте: {i}")
    save_data(cats, prods)


if __name__ == "__main__":
    main()
