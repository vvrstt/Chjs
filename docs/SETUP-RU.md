# Ad Ways: запуск проекта с нуля

Подробная инструкция «шаг за шагом» для того, чтобы **весь проект заработал**:
бот в Telegram, Mini App на GitHub Pages и бэкенд на Render.

Инструкция составлена «под копипаст»: везде указано, что именно нажать/вставить
и как понять, что шаг получился.

---

## 0. Что получится в итоге

```text
Telegram
  ├── бот @your_bot        → /start → кнопка «Открыть Mini App»
  └── Mini App (GitHub Pages) https://<user>.github.io/<repo>/
          │  POST /api/analyze + X-Telegram-Init-Data
          ▼
     Render Web Service https://<service>.onrender.com
          ├── FastAPI   /health /api/analyze /webhook
          ├── aiogram   приём апдейтов через webhook
          └── Telethon  аккаунт из StringSession → Telegram API
```

Компоненты и что для них нужно:

| Компонент | Где живёт | Что нужно |
| --- | --- | --- |
| Бот | Telegram | токен от @BotFather |
| Бэкенд | Render (free) | `BOT_TOKEN`, `API_ID`, `API_HASH`, `TELETHON_SESSION` |
| Mini App | GitHub Pages | статика из `frontend/` + URL бэкенда |
| Сессия Telethon | ваш ПК, один раз | номер аккаунта Telegram |

**Порядок важен:** сессия → фронтенд на Pages → бэкенд на Render (ему нужен
URL Pages) → кнопка в боте → проверка.

---

## 1. Подготовка (5–10 минут)

### 1.1. Репозиторий на GitHub

1. Создайте репозиторий (можно приватный) и запушьте код:

   ```bash
   git clone <ваш-репозиторий> chjs
   cd chjs
   # код уже в ветке с проектом; если переносите вручную — скопируйте backend/, frontend/, render.yaml, .github/
   ```

2. Убедитесь, что на месте:

   ```text
   backend/  frontend/  .github/workflows/  render.yaml  README.md
   ```

### 1.2. Бот

1. Откройте [@BotFather](https://t.me/BotFather) → `/newbot`.
2. Имя и username (должен заканчиваться на `bot`).
3. Сохраните токен вида `7123456789:AAH...` — это `BOT_TOKEN`.

### 1.3. API_ID и API_HASH

1. <https://my.telegram.org> → войдите по номеру телефона.
2. **API development tools** → **Create new application**. Поля:

   | Поле | Что вписать |
   | --- | --- |
   | **App title** | любое, например `Ad Ways` |
   | **Short name** | латиница/цифры, 5–32 символа, например `chjsanalyzer` |
   | **URL** | **можно оставить пустым** — ссылка на сайт не нужна |
   | **Platform** | любая, например `Desktop` или `Other` |
   | **Description** | можно оставить пустым |

3. **Create application** → скопируйте `App api_id` (число) и
   `App api_hash` (32 символа).

> На один номер телефона Telegram выдаёт **один** `api_id`. Если приложение
> уже создавалось раньше, страница покажет его — используйте эти же значения,
> повторно создавать не нужно. `App title` и `Short name` можно менять позже,
> `URL` — нет; поэтому пустой URL — нормальный вариант.

> Эти данные привязаны к аккаунту. Не публикуйте их.

### 1.4. Python на своём ПК

Нужен Python **3.11** — на этой версии проверены зависимости.

```bash
python --version        # 3.11.x
```

Если версия другая — поставьте 3.11 с [python.org](https://www.python.org/downloads/).

---

## 2. Генерация `TELETHON_SESSION` (один раз)

Сессия — это авторизация аккаунта без файлов `.session`. Её нельзя
сгенерировать на Render: нужен интерактивный вход с кодом из Telegram,
а на free-плане Render **нет shell/SSH** (Render прямо это ограничивает).
Поэтому сессия создаётся на устройстве, где вы можете выполнить код.

### Вариант A — только телефон (Google Colab)

1. Откройте файл [`backend/colab_generate_session.ipynb`](../backend/colab_generate_session.ipynb)
   в репозитории на GitHub → **Open in Colab** (или загрузите его на
   <https://colab.research.google.com> через **File → Upload notebook**).
2. Вторая ячейка: впишите `API_ID` и `API_HASH` (из шага 1.3) и запустите — или
   оставьте их пустыми, тогда значения запросятся в процессе.
3. **Runtime → Run all**, далее по подсказкам: телефон, код из Telegram,
   пароль 2FA.
4. Скрипт напечатает `TELETHON_SESSION` и параллельно отправит копию в
   **«Избранное»** (Saved Messages) в Telegram — на телефоне оттуда удобно
   скопировать строку целиком.
5. Вставьте строку в Render (шаг 4.2) и удалите сообщение из «Избранного».

> Colab-аккаунт не получает доступ к вашему Telegram: код выполняется в
> временной виртуалке, сессия уходит только вам. Но не вводите данные на
> чужих ноутбуках и очищайте выводы ячеек после (`Edit → Clear all outputs`).

### Вариант B — телефон через Termux (Android)

```bash
pkg update && pkg install python -y
pip install telethon python-dotenv
python generate_session.py        # скопируйте backend/generate_session.py на телефон
```

Минус: клавиатура на телефоне, но работает без Colab и Google-аккаунта.

### Вариант C — свой ПК (если появится доступ)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python generate_session.py
```

Скрипт спросит:

1. `API_ID` — число из шага 1.3;
2. `API_HASH` — строка из шага 1.3;
3. номер телефона в формате `+79991234567`;
4. код из Telegram (или SMS);
5. пароль 2FA, если он включён.

В конце появится:

```text
Успешно вошли как: Иван @ivan (id=123456789)
Строка TELETHON_SESSION:
1BVtsOK4Bu...очень_длинная_строка...9Q=
```

**Скопируйте строку целиком** (она длинная, одна строка без пробелов).
Проверьте, что:

* скопирован и первый символ `1`, и последний `=`;
* нет переносов строки, кавычек и пробелов.

> Аккаунт, которым генерируете сессию, будет читать статистику каналов.
> Лучше завести отдельный аккаунт без личных чатов. Строка = полный доступ
> к аккаунту: не кладите её в git, чаты и скриншоты.

Если что-то пошло не так, см. [DEVELOPMENT.md](DEVELOPMENT.md#6-частые-проблемы-при-разработке).

---

## 3. Фронтенд на GitHub Pages (5 минут)

Пока бэкенда нет — это нормально: страница откроется, но проверка будет
ругаться «API не настроен».

### 3.1. Выберите источник публикации

**Важно:** в режиме **Deploy from a branch** GitHub показывает только папки
`/ (root)` и `/docs` — папки `/frontend` в этом списке **нет и не будет**.
Если у вас в выборе только root и docs, это именно тот режим.

Нужен режим **GitHub Actions**:

1. **Settings → Pages → Build and deployment**.
2. **Source**: смените `Deploy from a branch` на **`GitHub Actions`**.
   (папку после этого выбирать не нужно — workflow сам публикует `frontend/`)

Если пункт `GitHub Actions` недоступен или настройки не сохраняются:
проверьте, что вы **админ репозитория** (Settings у остальных участников нет),
затем повторите.

#### «GitHub Pages Jekyll» или «Static HTML» — что выбрать?

| Карточка | Что делает | Нужна ли нам |
| --- | --- | --- |
| **GitHub Pages Jekyll** | собирает Jekyll-сайт (Ruby, `_config.yml`, тема) | **нет** — у нас обычная статика |
| **Static HTML** | просто выкладывает файлы репозитория без сборки | **да** — но лучше наш готовый workflow |

Обе карточки создают **новый файл workflow** в `.github/workflows/` и при
неаккуратном выборе перезапишут наш `pages.yml`. Правильный ответ для
этого проекта — **не выбирать ни одну**: workflow
**Deploy Mini App to GitHub Pages** уже лежит в репозитории и публикует
именно `frontend/` (карточка Static HTML по умолчанию публикует весь
репозиторий — то есть корень без `index.html`).

Если карточки всё же нужны:

* выбирайте **Static HTML**;
* в созданном файле замените `path: '.'` на `path: 'frontend'`;

> Уже включённый Pages с источником `/ (root)` тоже даст 404 на
> `https://<user>.github.io/<repo>/`: в корне репозитория нет `index.html`,
> сайт лежит в `frontend/`.

### 3.2. Запустите публикацию

Workflow **Deploy Mini App to GitHub Pages** уже в репозитории. Он
запускается сам при изменениях в `frontend/`, либо вручную:

GitHub → **Actions** → **Deploy Mini App to GitHub Pages** → **Run workflow**
(ветка `main`) → **Run workflow**.

Дождитесь зелёной галочки. В логах шага **Deploy** будет строка:

```text
Environment URL: https://<username>.github.io/<repo>/
```

> Для первых запусков в репозитории нужен хотя бы один коммит в `main`
> с папкой `frontend/` (он уже есть после мержа PR #1).

> Если workflow падает на шаге **Setup Pages** («Get Pages site failed»):
> либо включите Pages (Settings → Pages → Source: GitHub Actions), либо
> оставьте `enablement: true` в `pages.yml` — он пытается включить Pages
> автоматически, но иногда требует прав администратора.

> Если workflow падает на шаге **Deploy** с «Deployment failed, try again
> later.» — это сбой на стороне GitHub (артефакт и Setup Pages проходят).
> Перезапустите: **Re-run all jobs** или в терминале
> `gh workflow run pages.yml --ref main`. Обычно со второй попытки успешно;
> до успешного деплоя сайт остаётся на предыдущей версии.

> Если репозиторий приватный не на платном плане, GitHub Pages может быть
> недоступен — сделайте репозиторий публичным.

### 3.2.1. Вариант без Actions (через `/docs`)

Если включить Actions-режим не получается:

1. Settings → Pages → Source: **Deploy from a branch** → ветка `main`,
   папка **`/docs`**.
2. Добавьте в `docs/` файлы Mini App — скопируйте туда `index.html`,
   `style.css`, `app.js`, `config.js` из `frontend/`.
   Минус: файлы придётся поддерживать в двух местах.

Рекомендуемый путь всё-таки **GitHub Actions** — он не требует копирования.

### 3.3. Проверьте страницу

Откройте `https://<username>.github.io/<repo>/` — увидите интерфейс Ad Ways
(в браузере тема светлая/тёмная по системе). Запишите точный URL:

```text
WEBAPP_URL = https://<username>.github.io/<repo>
```

**Без слэша на конце!** Именно эта строка понадобится на Render и в BotFather.

---

## 4. Бэкенд на Render (10–15 минут)

Бесплатный тариф: 1 CPU, 512 MB, засыпает через ~15 минут без запросов.
Проект уже оптимизирован под это.

### 4.1. Создайте Web Service

Вариант A — вручную:

1. [dashboard.render.com](https://dashboard.render.com) → **New** → **Web Service**.
2. Подключите GitHub-репозиторий.
3. Заполните:

   | Поле | Значение |
   | --- | --- |
   | **Name** | `chjs-api` (или любое) |
   | **Region** | Frankfurt (ближе к Европе) |
   | **Branch** | `main` |
   | **Root Directory** | `backend` |
   | **Runtime** | `Python 3` |
   | **Build Command** | `pip install --no-cache-dir -r requirements.txt` |
   | **Start Command** | `uvicorn main:app --host 0.0.0.0 --port $PORT` |
   | **Instance Type** | `Free` |
   | **Health Check Path** | `/health` |

   > **Root Directory = `backend`** — критично: там `requirements.txt` и
   > `main.py`. Start Command запускается из этой папки.

Вариант B — через Blueprint:

1. **New** → **Blueprint** → выберите репозиторий.
2. Render прочитает `render.yaml` и создаст сервис сам.
3. Значения с `sync: false` (токены) нужно будет вписать вручную.

### 4.2. Добавьте переменные окружения

**Environment** → **Add Environment Variable** (или Bulk Edit):

| Переменная | Значение | Обязательно |
| --- | --- | --- |
| `BOT_TOKEN` | токен из шага 1.2 | да |
| `API_ID` | число из шага 1.3 | да |
| `API_HASH` | строка из шага 1.3 | да |
| `TELETHON_SESSION` | строка из шага 2 (целиком) | да |
| `WEBAPP_URL` | `https://<user>.github.io/<repo>` из шага 3.3 | да |
| `RENDER_EXTERNAL_URL` | `https://<service>.onrender.com` | да |
| `PYTHON_VERSION` | `3.11.4` | да |
| `POSTS_LIMIT` | `300` | нет |
| `WINDOW_DAYS` | `90` | нет |
| `PARTICIPANTS_LIMIT` | `100` | нет |
| `CACHE_TTL_SECONDS` | `3600` | нет |
| `LOG_LEVEL` | `INFO` | нет |
| `SERVE_FRONTEND` | `false` | нет |

Про тематику и CPM: см. [THEMES-RU.md](THEMES-RU.md).

Про окно анализа: `WINDOW_DAYS=90` — смотрим посты за последние 90 дней
(а если их меньше 10 — автоматически расширяем до 180). `POSTS_LIMIT=300` —
страховка от FloodWait на очень частых каналах: если в окне больше 300 постов,
берутся последние 300. Уменьшать `POSTS_LIMIT` стоит только если ловите
ограничения Telegram. `CACHE_TTL_SECONDS=3600` — тяжёлый анализ за период
кэшируется на час.

Про `RENDER_EXTERNAL_URL`: Render подставляет эту переменную сам, но
иногда она не видна при первом деплое. Откройте URL сервиса в браузере,
скопируйте его (вида `https://chjs-api.onrender.com`) и впишите вручную.

**Не добавляйте** `DISABLE_BOT` и не ставьте `SERVE_FRONTEND=true` в проде:
статика живёт на GitHub Pages.

### 4.3. Запустите деплой

**Manual Deploy** → **Deploy latest commit**. Логи должны закончиться так:

```text
INFO  chjs.config: Конфигурация: ...
INFO  chjs.analyzer: Telethon подключён как @ivan (id=...), кэш сущностей ограничен
INFO  chjs.bot: Меню-кнопка Mini App установлена: https://...github.io/...
INFO  chjs.bot: Вебхук установлен: https://...onrender.com/webhook
INFO  chjs.api: Приложение готово к работе
INFO:  Application startup complete.
```

Если в логах `Конфигурация: TELETHON_SESSION не задана` — переменная не
добавлена или сервис не перезапущен (Render применяет env только после
нового деплоя).

### 4.4. Проверьте health

```bash
curl https://<service>.onrender.com/health
```

Ожидаемый ответ:

```json
{"status":"ok","uptime_seconds":12,"telegram":"ok","bot":"ok","cache":null}
```

* `"telegram": "ok"` — сессия жива и Telethon подключился.
* `"bot": "ok"` — бот инициализирован и вебхук поставлен.
* `"not_configured"` / `"error"` — вернитесь к 4.2 и посмотрите логи.

### 4.5. Скажите фронтенду, где бэкенд

Возьмите **URL сервиса** в Render: откройте ваш Web Service — адрес показан
вверху страницы (например, `https://vvrstt-chjs.onrender.com`). Скопируйте
домен **без пути** и без слэша на конце.

Откройте `frontend/config.js` и замените URL:

```js
window.CHJS_CONFIG = {
  API_BASE_URL: "https://chjs-api.onrender.com"
};
```

Закоммитьте и запушьте (workflow Pages передеплоит страницу).

> Можно не трогать код: откройте Page с параметром
> `?api=https://chjs-api.onrender.com` — значение запомнится в браузере.
> Но для пользователей лучше зашить URL в `config.js`.

### 4.6. Не дайте Render усыплять контейнер

Free-инстанс засыпает через ~15 минут без трафика, первый запрос после
сна идёт ~30–50 секунд. Поставьте внешний пинг `GET /health` каждые
10–14 минут:

* **cron-job.org** → Create cronjob → URL `https://<service>.onrender.com/health`, каждые 10 минут;
* **UptimeRobot** → Monitor → HTTP(s) → тот же URL, интервал 5–10 минут;
* или GitHub Actions по расписанию (`schedule: cron: "*/10 * * * *"` с `curl`).

---

## 5. Подключите Mini App к боту (2 минуты)

Кнопку в `/start` бот создаёт сам из `WEBAPP_URL`. Дополнительно пропишите
URL в BotFather — так Mini App появится в меню бота и в поиске Telegram:

1. [@BotFather](https://t.me/BotFather) → `/mybots` → выберите бота.
2. **Bot Settings** → **Menu Button** → **Configure menu button**.
3. Вставьте `https://<username>.github.io/<repo>/` (со слэшем на конце — для меню это допустимо).
4. Название кнопки, например `Проверить канал`.

> Домен Mini App должен быть **HTTPS**. GitHub Pages это выполняет.
> Локальный `http://localhost` в BotFather прописать нельзя — для проверки
> в браузере этого и не нужно.

---

## 6. Проверка «всё работает» (чек-лист)

Пройдите сверху вниз, каждый пункт должен давать ожидаемый результат.

| # | Действие | Ожидаемо |
| --- | --- | --- |
| 1 | `https://<service>.onrender.com/health` | `{"status":"ok","telegram":"ok","bot":"ok"}` |
| 2 | `https://<user>.github.io/<repo>/` | интерфейс Ad Ways открывается |
| 3 | В боте: `/start` | приветствие + кнопка «🚀 Открыть Mini App» |
| 4 | Нажать кнопку в боте | открывается Mini App без ошибок |
| 5 | Ввести `@durov` → «Проверить» | карточка канала, метрики, шкала риска |
| 6 | Повторить тот же канал | ответ быстрее, в футере «из кэша» |
| 7 | Ввести `@BotFather` | карточка бота + пометка, что статистика скрыта |
| 8 | Ввести `t.me/+приватный_invite` | либо данные, либо понятное сообщение про приватность |
| 9 | Ввести мусор (`https://example.com/x`) | ошибка формата ссылки, без падения |
| 10 | Подождать 15 минут и повторить п.5 | первый запрос после сна до ~50 с, потом быстро |
| 11 | Render → Logs | видны строки `Проанализировано @durov: тип=channel, ...` |

Если п.5 отвечает `401` — см. раздел 7.1. Если `503 analyzer_unavailable` —
раздел 7.2.

---

## 7. Диагностика: код ошибки → что делать

### 7.1. Mini App не пускает (401)

| Сообщение | Причина | Что сделать |
| --- | --- | --- |
| «Не передан initData. Откройте приложение из Telegram.» | страница открыта в обычном браузере, а не из бота | открывайте кнопкой бота / меню; для отладки в браузере — `backend/dev_init_data.py` |
| «Подпись initData неверна» | `BOT_TOKEN` на Render ≠ токен бота, из которого открыли | сверьте токен, перезапустите Render |
| «Сессия Mini App устарела» | `INIT_DATA_MAX_AGE` истёк (по умолчанию сутки) | закройте и откройте Mini App заново |
| CORS-ошибка в консоли браузера | `WEBAPP_URL` не совпадает с реальным URL Pages | `WEBAPP_URL` = ровно `https://<user>.github.io` (origin без пути) |

### 7.2. `/api/analyze` отвечает 503

* `telegram: "not_configured"` в `/health` — не заданы `API_ID`, `API_HASH`
  или `TELETHON_SESSION`.
* `telegram: "error"` — сессия повреждена/отозвана, неверный `API_HASH`
  или Telegram недоступен. Смотрите Render → Logs: `Telethon не запущен: ...`.
  Пересоздайте сессию (шаг 2) и обновите переменную.
* «Telegram-клиент ещё подключается» — сервис только проснулся; повторите
  через 10–20 секунд.

### 7.3. Ошибки самого анализа

| Код | Что значит | Решение |
| --- | --- | --- |
| `invalid_target` | ссылка не распознана | форматы: `@username`, `https://t.me/username`, `t.me/+invite` |
| `not_found` | username не существует / invite истёк | проверьте ссылку |
| `private_target` | аккаунт сессии не в канале | добавьте аккаунт в канал или используйте публичный @username |
| `flood_wait` (429) | Telegram ограничил частоту | подождите `retry_after`; помогает отдельный аккаунт и кэш |
| `rate_limited` (429) | больше 20 проверок в минуту от одного пользователя | подождите минуту или поднимите `RATE_LIMIT_PER_MINUTE` |

### 7.4. Бот молчит

1. `/health` → `"bot": "ok"`?
2. Render → Logs: есть `Вебхук установлен: https://.../webhook`?
3. BotFather → `/mybots` → **Bot Settings** → **Webhook** не должен показывать
   посторонний URL. Вебхук переустанавливается при каждом старте сервиса.
4. Если в логах `Вебхук: неверный secret token` — на Render остался старый
   `WEBHOOK_SECRET`; удалите его (секрет выведется из токена автоматически)
   или пропишите тот же, что в Telegram.

### 7.5. Render падает / перезапускается

* Проверьте, что **Root Directory** = `backend`, иначе `uvicorn main:app` не найдёт модуль.
* Убедитесь, что нет `--workers` в Start Command: несколько Telethon-клиентов
  не влезут в 512 MB.
* `MemoryError`/OOM — уменьшите `POSTS_LIMIT` (например, до 30) и
  `PARTICIPANTS_LIMIT` (до 50).
* `PYTHON_VERSION=3.11.4` задан? На 3.12+ aiogram 3.27 может не импортироваться.

### 7.6. GitHub Pages отдаёт 404 на `config.js`/`app.js`

* Pages настроен на папку **`/frontend`**, а не на корень репозитория.
* В `index.html` пути относительные (`style.css`, `app.js`) — они работают,
  только если статика лежит в корне опубликованной папки.
* Посмотрите последний запуск workflow **Deploy Mini App to GitHub Pages**.

---

## 8. Локальный прогон всего стека (по желанию)

Прежде чем деплоить, можно убедиться, что всё работает у вас:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # заполните BOT_TOKEN, API_ID, API_HASH, TELETHON_SESSION
```

В `backend/.env` добавьте:

```dotenv
WEBAPP_URL=http://localhost:8000
SERVE_FRONTEND=true
```

```bash
uvicorn main:app --reload --port 8000
```

* <http://localhost:8000/health> → `telegram: ok`
* <http://localhost:8000/app/?api=same> → Mini App
* В браузере initData нет, поэтому проверка вернёт 401 — это ожидаемо.
  Для отладки API:

  ```bash
  python dev_init_data.py --curl "@durov"
  ```

Подробности — в [DEVELOPMENT.md](DEVELOPMENT.md).

---

## 9. Обновления и обслуживание

* **Новый код** → `git push` в `main`: Render передеплоит сервис
  (`autoDeploy: true` в `render.yaml`), Pages обновится workflow-ом.
* **Сессия отозвана** (сменили пароль, вышли из всех сессий, Telegram
  заблокировал аккаунт): снова шаг 2 (можно с телефона через Colab) →
  обновите `TELETHON_SESSION` на Render → Manual Deploy.
* **Сменили URL Pages** (переименовали репозиторий): обновите `WEBAPP_URL`
  на Render и Menu Button у BotFather.
* **Секреты**: `TELETHON_SESSION`, `BOT_TOKEN`, `API_HASH` не должны попадать
  в репозиторий. `.gitignore` уже исключает `.env` и `*.session`.

---

## 10. Чек-лист перед «боевым» использованием

- [ ] Репозиторий публичный, Pages работает по HTTPS
- [ ] `WEBAPP_URL` на Render = реальный URL Pages (без слэша)
- [ ] `RENDER_EXTERNAL_URL` = реальный URL сервиса, вебхук установлен
- [ ] `/health` возвращает `telegram: ok`, `bot: ok`
- [ ] Внешний пинг `/health` раз в 10–14 минут настроен
- [ ] `BOT_TOKEN`, `API_HASH`, `TELETHON_SESSION` не в git
- [ ] Для анализа используется отдельный аккаунт Telegram
- [ ] TestBot: `/start` → кнопка → анализ канала, чата и бота
- [ ] Ошибки 401/403/429/503 показывают понятный текст, а не «белый экран»

## Название бота и бренд

**В шапке Mini App видно имя бота, а не `<title>` страницы.** Если бренд
в интерфейсе и имя бота в BotFather расходятся, пользователь видит два
разных продукта — и это заметно именно в шапке, где смотреть некуда.
Сейчас бренд — **Ad Ways**.

Бот сам синхронизирует представление при старте (`backend/bot.py`):

| Что | Значение | Где видно |
| --- | --- | --- |
| `set_my_name` | `Ad Ways — проверка каналов` | шапка Mini App, список чатов |
| `set_my_short_description` | про антинакрутку и риск | карточка бота в поиске |
| `set_my_description` | полное описание + бесплатная квота | «О боте» |

Ошибка смены имени не роняет запуск: Telegram ограничивает частоту смены
(`Too Many Requests`), в логах будет предупреждение, а остальное
представление всё равно обновится.

Проверить результат можно без логов:

```
curl https://<сервис>.onrender.com/api/config
```

В ответе `brand`: `expected_name`, `actual_name`, `synced` (совпало ли
то, что знает Telegram) и `error` (текст отказа, если был).

**Если имя всё равно старое** — проверьте, что сервис перезапускался после
деплоя (Render делает это сам), и что в логах нет `Не удалось сменить имя
бота`. В крайнем случае имя меняется в @BotFather → `/setname`.
