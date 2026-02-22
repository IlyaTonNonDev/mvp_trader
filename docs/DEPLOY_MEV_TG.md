# Деплой на mev.tg (Timeweb 89.19.212.79)

Домен: **mev.tg** (Netim.com)  
Сервер: **89.19.212.79** (Timeweb, SSH root@89.19.212.79)

---

## 1. DNS в Netim.com

1. Зайди в [netim.com](https://www.netim.com) → **Мои домены** → **mev.tg** → управление DNS (Zone / DNS Management).
2. Добавь или измени **A-запись**:

   | Тип | Имя (Host) | Значение / Target | TTL |
   |-----|------------|-------------------|-----|
   | A   | @          | 89.19.212.79      | 300 |

   (Для корня домена в Netim поле «Имя» часто оставляют пустым или ставят `@`.)

3. Сохрани. Подожди 5–15 минут, потом проверь с компьютера:
   ```bash
   ping mev.tg
   ```
   Должен отвечать **89.19.212.79**.

---

## 2. Подключение к серверу и подготовка

На своём компьютере:

```bash
ssh root@89.19.212.79
```

На сервере (если уже есть nginx/apache — останавливаем, чтобы освободить 80 порт):

```bash
sudo systemctl stop nginx 2>/dev/null || true
sudo systemctl stop apache2 2>/dev/null || true
sudo apt update && sudo apt upgrade -y
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
```

Выйти и зайти снова по SSH, затем:

```bash
docker --version
docker compose version
```

---

## 3. Загрузка проекта на сервер

**Вариант А — с твоего Mac через SCP** (в терминале на Mac):

```bash
cd "/Users/ilabulycev/Desktop/Cursor Apps/HL ALGO TRADE"
scp -r . root@89.19.212.79:/opt/trading-bot
```

**Вариант Б — на сервере через Git** (если проект в GitHub/GitLab):

```bash
sudo mkdir -p /opt
cd /opt
sudo git clone ВСТАВЬ_URL_РЕПО trading-bot
sudo chown -R $USER:$USER trading-bot
cd trading-bot
```

Дальше команды — **на сервере** в каталоге `/opt/trading-bot`.

---

## 4. Файл .env на сервере

На сервере:

```bash
cd /opt/trading-bot
cp .env.example .env
nano .env
```

Вставь или подставь (обязательно замени пароли и ключи):

```env
APP_ENV=production
APP_SECRET_KEY=СГЕНЕРИРУЙ_КОМАНДОЙ_НИЖЕ
DOMAIN=mev.tg
POSTGRES_PASSWORD=придумай_сложный_пароль
DATABASE_URL=postgresql+asyncpg://trading:ТОТ_ЖЕ_ПАРОЛЬ_ЧТО_ВЫШЕ@db:5432/trading_bot
REDIS_URL=redis://redis:6379/0

APP_PUBLIC_URL=https://mev.tg
TMA_URL=https://mev.tg

TELEGRAM_BOT_TOKEN=токен_от_BotFather
OPENAI_API_KEY=sk-...
ARBITRUM_RPC_URL=https://arb-mainnet.g.alchemy.com/v2/твой_ключ

HL_BUILDER_ADDRESS=твой_builder_адрес_если_есть
```

Сгенерировать `APP_SECRET_KEY` (на сервере или у себя):

```bash
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Вставь вывод в строку `APP_SECRET_KEY=`. Сохрани: `Ctrl+O`, Enter, `Ctrl+X`.

---

## 5. SSL-сертификат (один раз)

Убедись, что `mev.tg` уже указывает на 89.19.212.79 (`ping mev.tg`). На сервере:

```bash
cd /opt/trading-bot
./scripts/deploy.sh ssl
```

Введи email при запросе. Должно появиться сообщение об успешном получении сертификата.

---

## 6. Запуск

```bash
cd /opt/trading-bot
./scripts/deploy.sh deploy
```

Подожди 1–2 минуты. Проверка:

```bash
curl -s https://mev.tg/health
# Ожидается: {"status":"ok"}
```

---

## 7. BotFather

В Telegram: @BotFather → **Menu Button** для бота → URL: **https://mev.tg**

---

## 8. Очистка неиспользуемых файлов (после заливки)

На сервере после деплоя можно удалить лишнее (marketplace, social, тесты, docs), чтобы освободить место:

```bash
cd /opt/trading-bot
chmod +x scripts/clean_server_unused.sh   # один раз, если нужно
./scripts/clean_server_unused.sh          # покажет список, без удаления
./scripts/clean_server_unused.sh --yes    # удалит перечисленные файлы/папки
```

Контейнеры от этого не пострадают — образ уже собран. Удаляются только файлы в каталоге проекта на диске.

---

## Полезные команды на сервере

```bash
cd /opt/trading-bot
./scripts/deploy.sh logs        # логи
./scripts/deploy.sh logs backend
./scripts/deploy.sh status     # статус контейнеров
./scripts/deploy.sh update     # обновить только backend после правок
./scripts/deploy.sh stop       # остановить всё
./scripts/deploy.sh start      # запустить снова
```

После деплоя:
- TMA: https://mev.tg
- Страница builder fee: https://mev.tg/hl-approve?p=...&s=...
