# Ad Ways — аудит Telegram-каналов, чатов и ботов

MVP Mini App, который показывает охваты, вовлечённость и **риск накрутки 0–100**
для Telegram-канала, чата или бота.

* **Бэкенд** — Python, FastAPI + aiogram 3 (webhook) + Telethon, один процесс
  и один `asyncio` loop. Рассчитан на бесплатный Render: 1 CPU, 512 MB.
* **Фронтенд** — статика на Vanilla JS для GitHub Pages, работает как
  Telegram Mini App (тема, `initData`, тактильная отдача).

Никаких `pandas`/`numpy`, никаких `.session`-файлов и SQLite: Telethon
работает через `StringSession` из переменной окружения, кэш — в памяти.

> **С чего начать:** пошаговая инструкция «запустить всё с нуля» —
> **[docs/SETUP-RU.md](docs/SETUP-RU.md)**. Локальная разработка и отладка —
> **[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)**. Интерфейс, вкладки и
> рекламный калькулятор — **[docs/UI-RU.md](docs/UI-RU.md)**. Тематики и
> CPM — **[docs/THEMES-RU.md](docs/THEMES-RU.md)**. Полный список
функционала (для штурма и рекламы) —
**[docs/FUNCTIONALITY-RU.md](docs/FUNCTIONALITY-RU.md)**. Ниже — краткая версия.

---

## Структура проекта

```text
Chjs/                         # имя репозитория и каталогов, не бренд
├── backend/
│   ├── main.py               # FastAPI: /health, /api/analyze, /webhook, статика
│   ├── analyzer.py           # Telethon, сбор метрик, скоринг накрутки, TTLCache
│   ├── themes.py             # тематика канала и рыночный CPM (27 категорий)
│   ├── security.py           # HMAC-проверка initData, rate limit
│   ├── config.py             # настройки из .env / переменных Render
│   ├── bot.py                # aiogram: /start, /help, меню Mini App, вебхук
│   ├── generate_session.py   # локальный скрипт получения StringSession
│   ├── colab_generate_session.ipynb  # то же самое с телефона (Google Colab)
│   ├── dev_init_data.py      # подписанная initData для локальных тестов API
│   ├── requirements.txt
│   ├── runtime.txt
│   ├── .env.example
│   └── tests/                # pytest без сети: скоринг, initData, лимиты
├── frontend/
│   ├── index.html
│   ├── style.css
│   ├── app.js
│   └── config.js             # API_BASE_URL вашего Render-сервиса
├── docs/
│   ├── SETUP-RU.md           # запуск проекта с нуля, чек-лист, диагностика
│   └── DEVELOPMENT.md        # локальная разработка
├── .github/workflows/
│   ├── pages.yml             # авто-деплой frontend/ на GitHub Pages
│   └── backend-ci.yml        # тесты бэкенда
├── render.yaml               # Blueprint для Render
└── README.md
```

---

## 1. Локальная генерация сессии Telethon

`StringSession` — это единственный способ хранить авторизацию без файлов.
Сессия создаётся **один раз на своём ПК**.

1. Получите `API_ID` и `API_HASH`: <https://my.telegram.org> → *API development tools*
   (поле URL можно оставить пустым).
2. Сгенерируйте сессию любым удобным способом:

   * **с телефона, без ПК** — ноутбук [`backend/colab_generate_session.ipynb`](backend/colab_generate_session.ipynb)
     в Google Colab (**Runtime → Run all**), строка также придёт в «Избранное» Telegram;
   * **на ПК**:

     ```bash
     cd backend
     python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
     pip install -r requirements.txt
     python generate_session.py
     ```

3. Введите номер телефона, код из Telegram и пароль 2FA (если включён).
4. Скопируйте напечатанную строку `1BVtsOK...` — это и есть `TELETHON_SESSION`.

> Строка даёт полный доступ к аккаунту. Не коммитьте её, не публикуйте
> в чатах и скриншотах. Для анализа лучше завести отдельный аккаунт
> без личных чатов (риск ограничений снижается).

---

## 2. Деплой бэкенда на Render (free)

1. Запушьте репозиторий на GitHub.
2. Render → **New → Web Service** (или **New → Blueprint**, если хотите
   использовать `render.yaml`):
   * **Root Directory**: `backend`
   * **Runtime**: Python 3.11 (`runtime.txt` / `PYTHON_VERSION=3.11.4`)
   * **Build Command**: `pip install --no-cache-dir -r requirements.txt`
   * **Start Command**:

     ```bash
     uvicorn main:app --host 0.0.0.0 --port $PORT
     ```

   * **Health Check Path**: `/health`
3. Environment → добавьте переменные:

   | Переменная | Обязательно | Что это |
   | --- | --- | --- |
   | `BOT_TOKEN` | да | токен от @BotFather |
   | `API_ID`, `API_HASH` | да | с my.telegram.org |
   | `TELETHON_SESSION` | да | строка из `generate_session.py` |
   | `WEBAPP_URL` | да | URL GitHub Pages, **без** `/` в конце |
   | `RENDER_EXTERNAL_URL` | да | `https://<service>.onrender.com` (Render обычно заполняет сам) |
   | `WEBHOOK_SECRET` | нет | если не задан — стабильно выводится из `BOT_TOKEN` |
   | `POSTS_LIMIT` | нет | сколько постов анализировать, по умолчанию `50` |
   | `PARTICIPANTS_LIMIT` | нет | выборка участников чата, по умолчанию `100` |
   | `CACHE_TTL_SECONDS` | нет | TTL кэша, по умолчанию `900` (15 мин) |
   | `RATE_LIMIT_PER_MINUTE` | нет | лимит проверок на пользователя, `20` |

4. Проверьте: `https://<service>.onrender.com/health` → `{"status":"ok", ...}`.
   При старте сервис сам вызывает `setWebhook` на `RENDER_EXTERNAL_URL/webhook`.

> **Не давайте Render усыплять контейнер.** Free-инстанс засыпает через
> 15 минут без трафика, а после простоя просыпается ~50 секунд.
> Настройте бесплатный пинг `GET /health` каждые 10–14 минут через
> cron-job.org / UptimeRobot / GitHub Actions (`schedule: cron: "*/10 * * * *"`).

> **Один воркер.** Запускайте `uvicorn` без `--workers` и без `gunicorn`:
> несколько процессов × (Telethon + aiogram) не влезут в 512 MB и будут
> конфликтовать за вебхук.

---

## 3. Фронтенд на GitHub Pages

1. В `frontend/config.js` укажите URL бэкенда:

   ```js
   window.CHJS_CONFIG = { API_BASE_URL: "https://chjs-api.onrender.com" };
   ```

2. GitHub → **Settings → Pages → Build and deployment → Source: GitHub Actions**
   — workflow `pages.yml` сам публикует папку `frontend/`.
   Режим «Deploy from a branch» здесь **не подходит**: он предлагает только
   `/` и `/docs`, а Mini App лежит в `frontend/`. Если оставить `/ (root)`,
   сайт вернёт 404 — в корне репозитория нет `index.html`.
3. Получите URL вида `https://<user>.github.io/<repo>/` и пропишите его в Render
   как `WEBAPP_URL` (без слэша на конце), затем перезапустите сервис.
4. @BotFather → `/mybots` → ваш бот → **Bot Settings → Menu Button** (или
   **Configure Mini App**) → вставьте URL GitHub Pages.
   Кнопку в `/start` бот создаёт сам из `WEBAPP_URL`.

Локальная проверка без Telegram:

```bash
# вариант 1: бэкенд сам раздаёт frontend/ (из папки backend/)
SERVE_FRONTEND=true uvicorn main:app --port 8000
# → http://localhost:8000/app/?api=same

# вариант 2: отдельный статический сервер
cd frontend && python -m http.server 3000
# → http://localhost:3000/?api=http://localhost:8000
```

В браузере нет `initData`, поэтому API ответит `401` — это ожидаемо.
Для отладки запросов используйте `python backend/dev_init_data.py --curl "@durov"`.

---

## 4. API

`POST /api/analyze`

```http
POST /api/analyze
Content-Type: application/json
X-Telegram-Init-Data: query_id=...&user=...&auth_date=...&hash=...

{ "url": "@durov", "init_data": "..." }   // init_data можно передать в теле
```

`initData` подписывается Telegram; сервер проверяет HMAC-SHA256
(`secret = HMAC("WebAppData", BOT_TOKEN)`), срок жизни `auth_date` —
`INIT_DATA_MAX_AGE` (по умолчанию сутки). Без валидной подписи — `401`.

Успешный ответ (сокращённо):

```json
{
  "ok": true,
  "data": {
    "entity": {"type": "channel", "title": "…", "username": "durov", "subscribers": 1284000},
    "stats": {"avg_views": 9650, "er_percent": 0.75, "cv_percent": 12.8, "posts_per_day": 1.04},
    "risk": {"score": 47, "level": "medium", "label": "Средний риск",
             "signals": [{"title": "Аномально низкий охват", "points": 28, "severity": "high"}]},
    "chat_quality": null,
    "bot_info": null,
    "notes": ["…"],
    "cached": false
  }
}
```

Ошибки всегда в одном формате:

```json
{"ok": false, "error": {"code": "flood_wait", "message": "…", "retry_after": 120}}
```

Коды: `invalid_init_data`, `init_data_expired`, `invalid_target`, `not_found`,
`private_target`, `flood_wait` (429), `rate_limited` (429),
`telegram_unauthorized`, `analyzer_unavailable`, `timeout`, `internal_error`.

`GET /health` — для пинга Render: `{"status": "ok", ...}`.

---

## 5. Как считается риск накрутки (0–100)

| Признак | Баллы |
| --- | --- |
| ER < 1% при ≥ 300 подписчиках | 28 |
| ER 1–3% | 16 |
| ER 3–6% | 7 |
| ER > 250% (просмотров больше, чем подписчиков) | 12 |
| CV просмотров < 3% (почти одинаковые цифры) | 25 |
| CV 3–8% | 18 |
| CV 8–15% | 9 |
| Регулярные выбросы по просмотрам (z-score ≥ 2,5) | 8 |
| 0 реакций при ≥ 2000 просмотров | 18 |
| < 0,5 реакций на 1000 просмотров | 12 |
| < 1,5 реакций на 1000 просмотров | 6 |
| Нет комментариев при ≥ 5000 просмотров и открытых обсуждениях | 8 |
| Участники без фото ≥ 70% / 50% | 18 / 9 |
| Без username ≥ 80% / 60% | 10 / 5 |
| Удалённые аккаунты ≥ 15% / 5% | 15 / 7 |
| Боты среди участников ≥ 10% | 5 |
| Уникальных авторов сообщений < 30% | 8 |
| Официальные флаги `scam` / `fake` | 35 / 35 |
| Ограничения Telegram (`restricted`) | 10 |

Уровни: **0–29** — зелёный, **30–59** — жёлтый, **60–100** — красный.
Каждый признак приходит с текстовым пояснением и вкладом в баллы.

Ограничения: оценки эвристические, не являются доказательством накрутки.
Для ботов Telegram не раскрывает внутреннюю статистику — показывается
только публичная информация с пометкой. Приватный ресурс, в котором не
состоит аккаунт сессии, показывается в ограниченном режиме.

---

## 6. Экономия памяти и лимиты Telegram

* `statistics`/`math` вместо `pandas`/`numpy`.
* `TelegramClient(..., receive_updates=False, entity_cache_limit=64,
  flood_sleep_threshold=0)` + `BoundedStringSession`, которая чистит
  кэш сущностей — это главный источник роста памяти Telethon.
* Медиа не скачиваются: читаются только метаданные сообщений.
* `TTLCache(maxsize=100, ttl=900)` — повторная проверка того же канала
  не тратит лимиты Telegram.
* `FloodWaitError` → честный `429` с `retry_after`; `UsernameInvalidError`,
  `InviteHashExpiredError`, `ChannelPrivateError` → понятные сообщения.
* Семафор на 3 параллельных анализа и лимит запросов на пользователя.

---

## 7. Разработка и тесты

```bash
cd backend
pip install -r requirements.txt pytest
python -m pytest tests -q
uvicorn main:app --reload --port 8000   # SERVE_FRONTEND=true для раздачи frontend/
```

Тесты не ходят в сеть: проверяются нормализация ссылок, формулы ER/CV,
скоринг, подпись `initData` и rate limiter.

Полная инструкция по локальному запуску, отладке `initData` и типичным
ошибкам — [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

---

## 8. Частые проблемы

| Симптом | Причина / решение |
| --- | --- |
| `{"telegram": "error"}` в `/health` | неверные `API_ID/API_HASH`, повреждённая `TELETHON_SESSION` или сеть недоступна (сервис сам повторяет попытки) |
| Mini App пишет «Откройте приложение из Telegram» | запрос без `initData`: открывайте через кнопку бота, а не напрямую по ссылке |
| `401` на все запросы | `BOT_TOKEN` на бэкенде не совпадает с ботом, из которого открыли Mini App |
| Кнопка в `/start` не появляется | `WEBAPP_URL` пуст или не `https://` |
| `429 flood_wait` | Telegram ограничил аккаунт сессии — подождите; помогает отдельный аккаунт для анализа |
| Пустые метрики у канала | у аккаунта сессии нет доступа (приватный канал) или в канале нет открытых постов |
| Render «спит» и первый запрос долгий | добавьте внешний пинг `/health` каждые 10–14 минут |
