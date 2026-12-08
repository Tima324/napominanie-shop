# Napominanie Shop — сайт-каталог

Каталог товаров из Telegram-канала [@napominanie_shop](https://t.me/napominanie_shop). Покупатель смотрит товары, открывает карточку с фото и описанием и пишет в Telegram или WhatsApp с готовым сообщением о товаре.

## Файлы
- `index.html` — сайт (дизайн и логика).
- `products.js` — список товаров: название, описание, цена, категория, фото.
- `img/p/` — фото товаров.
- `love.html` — прежняя страница «Я люблю тебя ради Аллаха».

## Контакты
В `index.html` в блоке `CONFIG`:
- `telegram` — ник для заказов (сейчас `timaev_e`);
- `whatsapp` — номер WhatsApp только цифрами, например `79991234567`. Если оставить пустым, кнопки WhatsApp скрываются.

## Публикация (GitHub Pages)
Settings → Pages → Source: *Deploy from a branch* → выбрать ветку и папку `/ (root)`.
