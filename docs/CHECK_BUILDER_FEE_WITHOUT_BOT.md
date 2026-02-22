# Проверка Builder Fee и логов без запущенного бота

Пошаговая инструкция, если бот не запущен: как проверить подключение builder fee и куда смотреть логи.

---

## Шаг 1. Переменные окружения

Убедись, что в `.env` (или в окружении при запуске) заданы:

- **`HL_BUILDER_ADDRESS`** — адрес builder-кода (обязательно для проверки builder fee). Если пусто — функциональность отключена.
- **`APP_SECRET_KEY`** — нужен для генерации/проверки ссылок на страницу подписи `/hl-approve`.
- **`APP_PUBLIC_URL`** — публичный URL приложения (например `https://your-app.com`), чтобы бот мог отдавать ссылку вида `APP_PUBLIC_URL/hl-approve?p=...&s=...`.
- Для тестов с **testnet**: `USE_TESTNET=true` или `HL_API_URL=https://api.hyperliquid-testnet.xyz`.

Для проверки **только** запросов к HL API (шаги 3–4) достаточно `HL_BUILDER_ADDRESS` и при необходимости `USE_TESTNET`.

---

## Шаг 2. Запуск только бэкенда (без бота)

Бот не нужен для проверки HL API и страницы `/hl-approve`. Подними только БД, Redis и backend.

**Вариант A — Docker (из корня проекта):**

```bash
cd "/Users/ilabulycev/Desktop/Cursor Apps/HL ALGO TRADE"
docker compose up -d db redis
docker compose run --rm -p 8000:8000 backend uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Или поднять backend как сервис (бот стартует, но без `TELEGRAM_BOT_TOKEN` он только пишет в лог и не мешает):

```bash
docker compose up -d
```

**Вариант B — локально (Python):**

```bash
cd backend
# виртуальное окружение и зависимости
pip install -r requirements.txt
# БД и Redis должны быть доступны (DATABASE_URL, REDIS_URL в .env)
uvicorn app.main:app --reload --port 8000
```

Логи в обоих случаях идут в **stdout** (терминал). При Docker их смотреть так: `docker compose logs -f backend`.

---

## Шаг 3. Проверка запросов к Hyperliquid (builder fee)

Проверить, что бэкенд умеет опрашивать HL и что builder настроен.

### 3.1. Запрос «одобрен ли builder fee для пользователя»

Функция `get_max_builder_fee(user_address, builder_address)` дергает HL Info API: `{"type": "maxBuilderFee", "user": "...", "builder": "..."}`.

**Через тесты:**

```bash
cd backend
pytest tests/test_hyperliquid.py -v -k builder
```

**Через интерактивный Python (из корня проекта, с настроенным `HL_BUILDER_ADDRESS` в .env):**

```bash
cd backend
python -c "
from app.config import settings
from app.core.hyperliquid import get_max_builder_fee

builder = settings.HL_BUILDER_ADDRESS
if not builder:
    print('HL_BUILDER_ADDRESS не задан')
    exit(1)
# подставь любой адрес HL (например свой)
user = '0x1234567890123456789012345678901234567890'
fee = get_max_builder_fee(user, builder)
print('maxBuilderFee для user:', fee)
"
```

Ожидание: число (например `0.0001`) если одобрено, иначе `None`.

### 3.2. Отправка подписи approveBuilderFee

Отправка в HL делается в `submit_builder_fee_signature()` в `app/core/hyperliquid.py`. В логах при успехе будет: `Builder fee submitted`, при ошибке — `submit_builder_fee_signature bad status` или `submit_builder_fee_signature failed`. Эту ветку без бота проще всего проверить через веб-страницу (шаг 5) или скрипт (шаг 6).

---

## Шаг 4. Проверка эндпоинтов builder fee на бэкенде

Бэкенд отдаёт:

- **GET `/hl-approve`** — страница подписи (нужны валидные `?p=...&s=...` из бота).
- **POST `/hl-approve/submit`** — приём подписи и вызов `submit_builder_fee_signature()`.

**Без бота** валидный токен `(p, s)` не сгенерировать (он создаётся в боте при нажатии «Выдать разрешение»). Можно проверить только поведение:

- Без параметров или с неверными `p`, `s`:
  ```bash
  curl -s -o /dev/null -w "%{http_code}" "http://localhost:8000/hl-approve"
  ```
  Ожидание: **400** (неверная/устаревшая ссылка).

- Если `HL_BUILDER_ADDRESS` пустой:
  ```bash
  # при пустом HL_BUILDER_ADDRESS страница не отдаётся — 503
  curl -s "http://localhost:8000/hl-approve?p=xxx&s=yyy"
  ```
  Ожидание: **503** с текстом «Builder fee отключён» или **400** из-за неверного токена.

Health:

```bash
curl -s http://localhost:8000/health
# {"status":"ok"}
```

---

## Шаг 5. Проверка страницы подписи (с токеном из бота)

Чтобы полноценно проверить флоу «ссылка → страница → подпись → HL»:

1. Один раз запустить бота (или сгенерировать токен вручную через `build_hl_approve_token(telegram_id, wallet_id)` в коде).
2. Открыть в браузере ссылку вида:  
   `https://<APP_PUBLIC_URL>/hl-approve?p=<p>&s=<s>`  
   (для локального теста можно поднять backend с туннелем и задать `APP_PUBLIC_URL` на этот URL, либо тестировать по локальному адресу, если фронт/страница обращаются на тот же хост).
3. Подключить кошелёк (MetaMask/Rabby и т.д.), подписать.
4. В логах бэкенда искать: `Builder fee submitted` (успех) или `submit_builder_fee_signature bad status` / `submit_builder_fee_signature failed` (ошибка).

Без запущенного бота ты не получишь валидный `p` и `s`, поэтому полный флоу страницы проверяется уже при работающем боте.

---

## Шаг 6. Скрипт approve_builder_fee.py (без бота, но с БД)

Скрипт однократно вызывает `approve_builder_fee()` для кошелька пользователя по `telegram_id`. Нужны: поднятая БД, пользователь и кошелёк в БД, в .env — `HL_BUILDER_ADDRESS`.

**Запуск (из корня проекта):**

```bash
docker compose -f docker-compose.prod.yml run --rm \
  -v $(pwd)/backend/scripts:/app/scripts \
  backend python scripts/approve_builder_fee.py <telegram_id>
```

Пример:

```bash
docker compose -f docker-compose.prod.yml run --rm \
  -v $(pwd)/backend/scripts:/app/scripts \
  backend python scripts/approve_builder_fee.py 367102417
```

В логах контейнера/скрипта при успехе: `Builder fee approved` (из `app/core/hyperliquid.py`), в stdout скрипта: «Builder fee approved. You can place orders now.» При ошибке: «Approval failed or builder not configured. Check logs.»

---

## Шаг 7. Где смотреть логи

- **Structlog** пишет в stdout (консоль). Поля типа `user_id`, `error`, `status`, `builder=...` и т.д.
- **Docker:**  
  `docker compose logs -f backend`  
  Или по контейнеру: `docker logs -f <container_id>`.
- **Локальный uvicorn:** логи в том терминале, где запущен `uvicorn`.

Что искать по builder fee:

- `Builder fee submitted` — подпись успешно отправлена в HL.
- `Builder fee approved` — успешный вызов `approve_builder_fee()` (скрипт или auto-approve).
- `get_max_builder_fee failed` — ошибка запроса maxBuilderFee к HL.
- `submit_builder_fee_signature bad status` / `submit_builder_fee_signature failed` — ошибка отправки approveBuilderFee в HL.
- `Failed to approve builder fee` — ошибка в `approve_builder_fee()` (скрипт/авто-одобрение).

---

## Краткий чеклист (бот не запущен)

1. Задать в `.env`: `HL_BUILDER_ADDRESS`, при необходимости `APP_PUBLIC_URL`, `APP_SECRET_KEY`, `USE_TESTNET`.
2. Поднять только backend (+ db, redis): `docker compose up -d` или `uvicorn` локально.
3. Проверить HL: `pytest tests/test_hyperliquid.py -k builder` или вызов `get_max_builder_fee()` из Python.
4. Проверить эндпоинты: `curl .../hl-approve` → 400 без токена; `curl .../health` → ok.
5. (Опционально) При наличии пользователя в БД — запустить `approve_builder_fee.py <telegram_id>` и смотреть логи.
6. Логи: `docker compose logs -f backend` или вывод uvicorn в терминале; искать сообщения из списка выше.

После этого можно включать бота и проверять полный флоу: кнопка «Выдать разрешение» → ссылка → страница → подпись → логи `Builder fee submitted`.
