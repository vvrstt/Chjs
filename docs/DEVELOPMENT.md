# Локальная разработка

Инструкция по **полному деплою** — в [../README.md](../README.md) и
[SETUP-RU.md](SETUP-RU.md). Здесь — как запустить проект на своём компьютере.

## Что нужно

* Python **3.11** (на Render используется 3.11.4; на 3.12+ aiogram 3.27 может
  не импортироваться — проверяйте).
* Любой статический сервер для фронтенда (`python -m http.server` подойдёт).
* Для настоящего анализа — `API_ID`, `API_HASH`, `BOT_TOKEN` и `TELETHON_SESSION`.
  Без них сервис поднимется, но `/api/analyze` будет отвечать `503`.

## 1. Бэкенд

```bash
cd backend
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # потом заполните значения
```

Минимум для полноценной работы в `backend/.env`:

```dotenv
BOT_TOKEN=123456789:AA...
API_ID=1234567
API_HASH=0123456789abcdef0123456789abcdef
TELETHON_SESSION=1BVtsOK...
WEBAPP_URL=http://localhost:8000
SERVE_FRONTEND=true
```

`SERVE_FRONTEND=true` заставляет FastAPI раздавать `../frontend` по адресу
`http://localhost:8000/app/` — так проще всего проверять Mini App в браузере.

```bash
uvicorn main:app --reload --port 8000
```

* <http://localhost:8000/health> — `{"status":"ok","telegram":"ok",...}`
* <http://localhost:8000/app/?api=same> — Mini App, запросы идут на тот же origin
* <http://localhost:8000/docs> — Swagger

`SERVE_FRONTEND=false` (по умолчанию) — статику раздаёт отдельный сервер,
например `cd frontend && python -m http.server 3000`, тогда в `frontend/config.js`
или через `?api=http://localhost:8000` укажите бэкенд. `localhost:3000`
уже разрешён в CORS.

## 2. Как проверить API без Telegram

Telegram подписывает `initData`, поэтому обычный `curl` без подписи получит
`401`. Скрипт `backend/dev_init_data.py` подписывает данные вашим `BOT_TOKEN`
тем же алгоритмом:

```bash
cd backend
python dev_init_data.py --curl "@durov"
```

Команда напечатает готовый `curl` с заголовком `X-Telegram-Init-Data`,
который можно выполнить сразу. Без аргумента скрипт просто печатает строку
`initData` — её можно вставить в тело запроса:

```bash
python dev_init_data.py > /tmp/init.txt
curl -s -X POST http://localhost:8000/api/analyze \
  -H 'Content-Type: application/json' \
  --data-urlencode "init_data@/tmp/init.txt" \
  -d 'url=@durov'
```

> Это инструмент только для разработки. Он создаёт валидную подпись для
> произвольного пользователя, поэтому не должен быть доступен на проде
> (наружу он не торчит — это локальный CLI).

## 3. Проверка initData, если Mini App «не пускает»

| Симптом | Что проверить |
| --- | --- |
| `401 invalid_init_data` | `BOT_TOKEN` в `.env`/Render не совпадает с ботом, из которого открыт Mini App |
| `401 init_data_expired` | `INIT_DATA_MAX_AGE` слишком мал или часы сервера убежали; по умолчанию 86400 с |
| `401` в браузере на localhost | открывайте страницу из Telegram-клиента, а не как обычный сайт; для отладки — `dev_init_data.py` |
| `401` при `?api=` на чужой домен | в `webapp_url`/`CORS_EXTRA_ORIGINS` на бэкенде нет origin фронтенда |

## 4. Тесты и линтеры

```bash
cd backend
python -m pytest tests -q          # 19 тестов, без сети
python -m compileall -q .          # синтаксис
ruff check . --select E9,F         # если установлен ruff
node --check ../frontend/app.js    # синтаксис JS
```

Тесты по умолчанию используют фиктивные `API_ID=1` и пустую `StringSession`,
так что в Telegram ничего не уходит. Если экспортировать настоящие
`API_ID`, `API_HASH` и `TELETHON_SESSION`, объект `TelegramAnalyzer` всё
равно не подключается к сети — он только создаётся.

## 5. Как устроен процесс

```text
uvicorn (FastAPI)
 ├── lifespan: TelegramAnalyzer.start()  → connect + is_user_authorized
 │                └── фоновые повторные попытки, если сети ещё нет
 ├── lifespan: aiogram Bot + Dispatcher, setWebhook на RENDER_EXTERNAL_URL/webhook
 ├── GET  /health        — пинг Render, статус telegram/bot, размер кэша
 ├── POST /api/analyze   — initData → rate limit → Telethon → JSON
 └── POST /webhook       — secret token → Dispatcher.feed_webhook_update
```

Всё живёт в одном asyncio loop и одном процессе: так укладываемся в
бесплатный Render (1 CPU / 512 MB). Не запускайте `--workers > 1`:
несколько Telethon-клиентов и несколько вебхуков на один бот конфликтуют.

## 6. Частые проблемы при разработке

| Проблема | Решение |
| --- | --- |
| `ModuleNotFoundError: aiogram` после установки последней версии | зафиксируйте `aiogram==3.27.0` из `requirements.txt`; на Python 3.12+ aiogram 3.27 может падать |
| `TypeError: unhashable type: 'FailFast'` | это баг свежего aiogram на Python 3.11.2; используйте 3.27.0 |
| `telethon.errors.ApiIdInvalidError` | `API_ID`/`API_HASH` не от того аккаунта или скопированы с пробелом |
| `The key is not registered in the system` | `TELETHON_SESSION` обрезана; вставьте строку целиком, без переносов |
| `FloodWaitError` при отладке | кэш спасает не всегда: подождите, уменьшите `POSTS_LIMIT`, используйте отдельный аккаунт |
| `RuntimeError: Event loop is closed` при Ctrl+C | безобидно для uvicorn --reload; проверьте, что клиент закрывается в lifespan |
| Порт 8000 занят | `uvicorn main:app --port 8010` и `CORS_EXTRA_ORIGINS=http://localhost:8010` |
