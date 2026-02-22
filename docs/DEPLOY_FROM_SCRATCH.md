# Деплой с нуля: домен + хост + Nginx

Пошаговая настройка, если покупаешь домен и сервер с нуля.

---

## Что купить

### 1. Домен
- Любой регистратор (Reg.ru, Namecheap, Cloudflare, etc.).
- Любой домен, например `my-trading-bot.com` или поддомен `tma.mysite.com`.

### 2. VPS (сервер)
- **ОС:** Ubuntu 22.04 или 24.04.
- **Минимум:** 2 vCPU, 4 ГБ RAM, 40 ГБ SSD.
- **Рекомендуется:** 4 vCPU, 8 ГБ RAM, 80 ГБ SSD (как в DEPLOY.md).
- Примеры: Timeweb, Selectel, Reg.ru VPS, DigitalOcean, Hetzner, etc.
- После создания сохрани **IP-адрес сервера** (например `123.45.67.89`).

---

## Шаг 1. Настроить DNS (домен → сервер)

В панели управления доменом добавь **A-запись**:

| Тип | Имя (Host) | Значение (Value)     | TTL  |
|-----|------------|----------------------|------|
| A   | @          | IP_ТВОЕГО_СЕРВЕРА    | 300  |

Если нужен поддомен (например `tma.mysite.com`):

| Тип | Имя (Host) | Значение (Value)     | TTL  |
|-----|------------|----------------------|------|
| A   | tma        | IP_ТВОЕГО_СЕРВЕРА    | 300  |

Подожди 5–30 минут, пока DNS обновится. Проверка (подставь свой домен):

```bash
ping твой-домен.com
```

Должен отвечать IP твоего сервера.

---

## Шаг 2. Подключиться к серверу и подготовить ОС

```bash
ssh root@IP_ТВОЕГО_СЕРВЕРА
# или: ssh ubuntu@IP_ТВОЕГО_СЕРВЕРА
```

На сервере:

```bash
# Обновить систему
sudo apt update && sudo apt upgrade -y

# Установить Docker
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER

# Выйти и зайти по SSH снова, чтобы группа docker применилась
exit
```

Зайди снова по SSH и проверь:

```bash
docker --version
docker compose version
```

---

## Шаг 3. Загрузить проект на сервер

**Вариант А — через Git (если репозиторий есть):**

```bash
sudo mkdir -p /opt
cd /opt
sudo git clone https://github.com/ТВОЙ_ЛОГИН/HL-ALGO-TRADE.git trading-bot
# или твой URL репозитория
sudo chown -R $USER:$USER /opt/trading-bot
cd /opt/trading-bot
```

**Вариант Б — через SCP с твоего компьютера:**

На **своём компьютере** (в папке с проектом):

```bash
scp -r "/Users/ilabulycev/Desktop/Cursor Apps/HL ALGO TRADE" root@IP_ТВОЕГО_СЕРВЕРА:/opt/trading-bot
```

На сервере потом: `cd /opt/trading-bot`.

---

## Шаг 4. Создать и заполнить .env

На сервере:

```bash
cd /opt/trading-bot
cp .env.example .env
nano .env
```

Заполни минимум (подставь свои значения):

```env
# ── Обязательно ─────────────────────────────────────────────
APP_ENV=production
APP_SECRET_KEY=сгенерированный_ключ_ниже
DOMAIN=твой-домен.com
POSTGRES_PASSWORD=очень_сложный_пароль
TELEGRAM_BOT_TOKEN=токен_от_BotFather
OPENAI_API_KEY=sk-...
ARBITRUM_RPC_URL=https://arb-mainnet.g.alchemy.com/v2/твой_ключ

# Ссылка для страницы builder fee (тот же домен с https)
APP_PUBLIC_URL=https://твой-домен.com

# БД — пароль тот же, что POSTGRES_PASSWORD
DATABASE_URL=postgresql+asyncpg://trading:очень_сложный_пароль@db:5432/trading_bot
REDIS_URL=redis://redis:6379/0

# TMA и бот — тот же домен
TMA_URL=https://твой-домен.com
```

**Сгенерировать APP_SECRET_KEY** (на сервере или у себя локально):

```bash
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Вставь вывод в `APP_SECRET_KEY=`.

**Опционально (webhook вместо polling):** если хочешь webhook:

```env
TELEGRAM_WEBHOOK_URL=https://твой-домен.com/telegram/webhook
TELEGRAM_WEBHOOK_SECRET=случайная_длинная_строка_секрет
```

Сохрани файл (в nano: `Ctrl+O`, Enter, `Ctrl+X`).

---

## Шаг 5. Получить SSL-сертификат (Let's Encrypt)

На сервере **ничего не должно слушать порт 80** (nginx ещё не запущен). Выполни один раз:

```bash
cd /opt/trading-bot
./scripts/deploy.sh ssl
```

Введи email при запросе. Скрипт запустит certbot, получит сертификат для `DOMAIN` из `.env` и сохранит его в `certbot_conf/`. После успешного сообщения переходи к шагу 6.

Если ошибка «port 80 already in use» — останови другие веб-серверы: `sudo systemctl stop nginx apache2` (если есть) и повтори.

---

## Шаг 6. Запустить проект (Nginx + Backend + БД)

```bash
cd /opt/trading-bot
./scripts/deploy.sh deploy
```

Скрипт соберёт образы (frontend, backend, nginx), поднимет контейнеры и подключит SSL. Подожди 1–2 минуты.

Проверка:

```bash
curl -s https://твой-домен.com/health
# Должно вернуть: {"status":"ok"}

# Страница builder fee (без токена вернёт 400 — это нормально)
curl -s -o /dev/null -w "%{http_code}" https://твой-домен.com/hl-approve
# Ожидается: 400
```

---

## Шаг 7. Настроить бота в Telegram (BotFather)

1. Открой @BotFather в Telegram.
2. `/mybots` → выбери своего бота → **Bot Settings** → **Menu Button** → установи URL: `https://твой-домен.com`.
3. Если используешь **webhook** (задал `TELEGRAM_WEBHOOK_URL` и `TELEGRAM_WEBHOOK_SECRET`), установи webhook вручную один раз (через API или скрипт). Если не задавал — бот работает в режиме **polling** (long polling), ничего дополнительно не нужно.

После этого бот должен отвечать в Telegram, а ссылка «Выдать разрешение» будет вести на `https://твой-домен.com/hl-approve?p=...&s=...` и открываться с телефона и в MetaMask.

---

## Шаг 8. (Опционально) Firewall

Рекомендуется открыть только 80 и 443:

```bash
sudo ufw allow 22
sudo ufw allow 80
sudo ufw allow 443
sudo ufw enable
```

Порт 22 — SSH, чтобы не потерять доступ.

---

## Краткая шпаргалка

| Действие              | Команда |
|------------------------|---------|
| Логи всех сервисов     | `./scripts/deploy.sh logs` |
| Логи backend           | `./scripts/deploy.sh logs backend` |
| Логи nginx             | `./scripts/deploy.sh logs nginx` |
| Статус контейнеров     | `./scripts/deploy.sh status` |
| Обновить только backend | `./scripts/deploy.sh update` |
| Остановить всё         | `./scripts/deploy.sh stop` |
| Запустить снова        | `./scripts/deploy.sh start` |

---

## Что куда ведёт (Nginx)

| URL на твоём домене        | Куда идёт запрос        |
|----------------------------|--------------------------|
| `https://домен/`           | Frontend (TMA)           |
| `https://домен/api/...`   | Backend (FastAPI)        |
| `https://домен/health`     | Backend (health check)   |
| `https://домен/hl-approve` | Backend (страница подписи builder fee) |
| `https://домен/telegram/webhook` | Backend (webhook Telegram) |

Всё это уже прописано в `nginx/nginx.conf`; при деплое конфиг подхватывается автоматически.
