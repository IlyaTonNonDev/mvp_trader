# Деплой HL AI Trading Bot

## Сеть Hyperliquid (mainnet / testnet)

- **Продакшен (по умолчанию):** сервис рассчитан на **mainnet** Hyperliquid (реальные средства). Все URL и контракты по умолчанию — мейннет.
- **Тестирование:** все автоматические и ручные проверки выполняются в **testnet**. Переключение без правок кода:
  - в `.env` задать **`USE_TESTNET=true`** — тогда используется testnet API и в интерфейсе бота показываются кран и тексты для testnet;
  - либо явно задать **`HL_API_URL=https://api.hyperliquid-testnet.xyz`** (при `USE_TESTNET=true` URL подставится автоматически).

Итог: для прода — не задавать `USE_TESTNET` или держать `USE_TESTNET=false`; для тестов — `USE_TESTNET=true`.

---

## Запуск тестов (backend)

Достаточно **Python 3.9+** (ничего не нужно качать с python.org — подойдёт системный `python3`). В проекте используется `pandas-ta-classic` (совместим с 3.9).

```bash
cd backend
python3 -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
python3 -m pytest tests/test_risk_on.py tests/test_backtester.py -v
```

Если в активированном venv команда `python` есть — можно вызывать `python -m pytest ...`.

---

## Миграция БД после удаления маркетплейса (Часть 2)

Если у вас уже развёрнута БД с таблицами маркетплейса и соцсети, после обновления кода выполните в PostgreSQL:

```sql
-- Подписки: новая схема (30 дней бесплатно)
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS source_strategy_id INTEGER REFERENCES strategies(id) ON DELETE SET NULL;
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS subscription_type VARCHAR(20) DEFAULT 'free';
ALTER TABLE subscriptions ALTER COLUMN pricing_id DROP NOT NULL;  -- если колонка есть
```

Таблицы `strategy_pricing`, `creator_earnings`, `posts`, `comments`, `post_likes` больше не используются; при необходимости их можно удалить вручную.

---

## Миграция БД для Risk-on (Часть 5)

Если обновляете существующую БД, выполните:

```sql
-- Настройки Risk-on у пользователя
ALTER TABLE users ADD COLUMN IF NOT EXISTS risk_on_enabled BOOLEAN DEFAULT FALSE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS risk_on_position_size_pct DOUBLE PRECISION;

-- Лог открытий Risk-on (один раз в день на пользователя)
CREATE TABLE IF NOT EXISTS risk_on_log (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    traded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    coin VARCHAR(20) NOT NULL,
    side VARCHAR(10) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_risk_on_log_user_id ON risk_on_log(user_id);
```

---

## Если бот перестал отвечать после обновления

В логах могут быть ошибки вида `column subscriptions.source_strategy_id does not exist` или `column users.risk_on_enabled does not exist`. Это значит, что в БД на сервере не применены миграции.

**Вариант 1:** если на сервере есть файл `scripts/migrate_server_columns.sql` (после синхронизации кода):

```bash
cat scripts/migrate_server_columns.sql | docker compose -f docker-compose.prod.yml exec -T db psql -U trading trading_bot
```

**Вариант 2:** если файла нет — выполните SQL одной командой (из корня проекта на сервере, например `/opt/trading-bot`):

```bash
docker compose -f docker-compose.prod.yml exec -T db psql -U trading trading_bot -v ON_ERROR_STOP=1 << 'SQL'
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS source_strategy_id INTEGER REFERENCES strategies(id) ON DELETE SET NULL;
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS subscription_type VARCHAR(20) DEFAULT 'free';
ALTER TABLE users ADD COLUMN IF NOT EXISTS risk_on_enabled BOOLEAN DEFAULT FALSE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS risk_on_position_size_pct DOUBLE PRECISION;
ALTER TABLE wallets ADD COLUMN IF NOT EXISTS builder_approved BOOLEAN DEFAULT FALSE;
ALTER TABLE wallets ADD COLUMN IF NOT EXISTS last_balance_usd DOUBLE PRECISION;
ALTER TABLE wallets ADD COLUMN IF NOT EXISTS last_balance_checked_at TIMESTAMPTZ;
CREATE TABLE IF NOT EXISTS risk_on_log (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, traded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), coin VARCHAR(20) NOT NULL, side VARCHAR(10) NOT NULL);
CREATE INDEX IF NOT EXISTS idx_risk_on_log_user_id ON risk_on_log(user_id);
SQL
```

После миграции перезапустите backend: `./scripts/deploy.sh update`.

---

## Функции бота: пресеты, /optimize, Risk-on

**Целевая сеть:** mainnet (реальные средства). Тесты — см. раздел «Сеть Hyperliquid» выше.

**Готовые стратегии (пресеты):** в боте в «Мои стратегии» доступен блок «Готовые стратегии». Пресеты: Interval/Mean Reversion, TP/SL+SMA+RSI, Grid, MA Crossover, Bollinger, RSI, MACD, ATR Breakout, Momentum, Stoch+EMA. Любой пресет можно добавить как черновик и запустить (бэктест и live). Монета и таймфрейм для сравнения пресетов задаются в конфиге: `OPTIMIZE_PRESET_COIN` (по умолчанию BTC), `OPTIMIZE_PRESET_TIMEFRAME` (1h).

**Команда /optimize:** без аргументов запускает бэктест всех пресетов за 30 и 90 дней, считает APR и выводит в чат топ-5 по среднему APR (одна монета/таймфрейм из конфига). С аргументами — прежний сценарий AI-оптимизации стратегии.

**Risk-on:** дополнительная стратегия «только в исключительные дни» (сильный дневной ход по BTC, порог в % задаётся в конфиге `RISK_ON_DAILY_RETURN_THRESHOLD_PCT`). В такие дни бот может открыть одну позицию (long при сильном росте, short при сильном падении) с плечом 25x–50x параллельно обычным стратегиям. Включение: **Настройки** в боте → «Risk-on: Вкл/Выкл». Размер позиции — в % от баланса (по умолчанию из `RISK_ON_POSITION_SIZE_PCT_DEFAULT`). Не более одного входа в день на пользователя.

---

## Требования к серверу

- **ОС**: Ubuntu 22.04+
- **CPU**: 4+ vCPU
- **RAM**: 8+ ГБ
- **SSD**: 80+ ГБ NVMe
- **Docker**: 24+
- **Docker Compose**: v2+
- **Домен**: направленный на IP сервера (A-запись)

---

## 1. Подготовка сервера

```bash
# Обновить систему
sudo apt update && sudo apt upgrade -y

# Установить Docker
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER

# Выйти и зайти снова, чтобы группа docker применилась
exit
```

## 2. Загрузка проекта

```bash
# Клонировать или загрузить проект
cd /opt
git clone <your-repo-url> trading-bot
cd trading-bot

# Или загрузить через scp:
# scp -r ./project root@your-server:/opt/trading-bot
```

## 3. Настройка .env

```bash
cp .env.example .env
nano .env
```

**Обязательные переменные:**

| Переменная | Описание | Как получить |
|---|---|---|
| `APP_SECRET_KEY` | Ключ шифрования | `python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `DOMAIN` | Домен для TMA | Настроить A-запись в DNS |
| `POSTGRES_PASSWORD` | Пароль БД | Придумать сложный |
| `TELEGRAM_BOT_TOKEN` | Токен бота | @BotFather в Telegram |
| `OPENAI_API_KEY` | Ключ OpenAI | platform.openai.com |
| `ARBITRUM_RPC_URL` | RPC для Arbitrum | alchemy.com или infura.io |
| `TMA_URL` | URL мини-приложения | `https://your-domain.com` |

**Важно**: `DATABASE_URL` должен совпадать с `POSTGRES_PASSWORD`:
```
DATABASE_URL=postgresql+asyncpg://trading:YOUR_PASSWORD@db:5432/trading_bot
```

## 4. Получение SSL-сертификата

```bash
# Убедись, что домен уже указывает на сервер (A-запись)
# и порт 80 свободен

./scripts/deploy.sh ssl
```

## 5. Запуск

```bash
./scripts/deploy.sh
```

После запуска:
- TMA: `https://your-domain.com`
- API: `https://your-domain.com/api/`
- Health: `https://your-domain.com/health`

## 6. Настройка бота в BotFather

В Telegram, у @BotFather:

1. `/mybots` → выбрать бота → **Bot Settings** → **Menu Button**
   - Установить URL: `https://your-domain.com`
   
2. **Bot Settings** → **Configure Mini App** (если есть)
   - URL: `https://your-domain.com`

---

## Управление

```bash
# Логи (всех сервисов)
./scripts/deploy.sh logs

# Логи конкретного сервиса
./scripts/deploy.sh logs backend
./scripts/deploy.sh logs nginx

# Статус
./scripts/deploy.sh status

# Обновить бэкенд (после git pull)
./scripts/deploy.sh update

# Остановить всё
./scripts/deploy.sh stop

# Полный передеплой
./scripts/deploy.sh deploy
```

## Бэкапы PostgreSQL

```bash
# Создать бэкап
docker compose -f docker-compose.prod.yml exec db \
  pg_dump -U trading trading_bot > backup_$(date +%Y%m%d).sql

# Восстановить
cat backup_20260208.sql | docker compose -f docker-compose.prod.yml exec -T db \
  psql -U trading trading_bot
```

## Обновление SSL

Certbot автоматически обновляет сертификат каждые 12 часов. Проверить:

```bash
docker compose -f docker-compose.prod.yml logs certbot
```

---

## Архитектура в production

```
Internet
   │
   ▼
┌─────────┐     ┌──────────────────┐
│  nginx   │────▶│  Frontend (HTML) │  /usr/share/nginx/html
│  :443    │     └──────────────────┘
│  (SSL)   │
│          │     ┌──────────────────┐
│  /api/*  │────▶│  Backend :8000   │  FastAPI + Gunicorn
│          │     │  (2 workers)     │
└─────────┘     └──────┬───────────┘
                       │
                ┌──────┴───────┐
                │              │
           ┌────▼────┐  ┌─────▼────┐
           │ Postgres │  │  Redis   │
           │  :5432   │  │  :6379   │
           └──────────┘  └──────────┘
```

## Мониторинг

```bash
# CPU / RAM / Disk
htop
df -h

# Docker ресурсы
docker stats

# Проверка здоровья
curl -s https://your-domain.com/health
```
