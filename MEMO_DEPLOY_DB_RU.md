# Памятка: деплой и доступ к БД (без Cursor)

Краткая инструкция на случай, если есть только SSH и ChatGPT.

## 1) Подключение к серверу

```bash
ssh root@<SERVER_IP>
```

Если проект деплоился по инструкции из `DEPLOY.md`, он лежит в `/opt/trading-bot`:

```bash
cd /opt/trading-bot
```

## 2) Быстрый деплой / перезапуск

```bash
./scripts/deploy.sh
```

Проверка статуса:

```bash
./scripts/deploy.sh status
```

Логи:

```bash
./scripts/deploy.sh logs
./scripts/deploy.sh logs backend
./scripts/deploy.sh logs nginx
```

Полный останов:

```bash
./scripts/deploy.sh stop
```

## 3) Первичный деплой (1 раз)

1. Настроить `.env`:

```bash
cp .env.example .env
nano .env
```

2. Получить SSL (домены должны быть привязаны к IP, порт 80 свободен):

```bash
./scripts/deploy.sh ssl
```

3. Запуск:

```bash
./scripts/deploy.sh
```

## 4) Обновление кода

```bash
git pull
./scripts/deploy.sh update
```

## 5) Доступ к PostgreSQL в production

В `docker-compose.prod.yml` база **не** публикуется наружу, доступ только из Docker.

Подключение к psql:

```bash
source .env
docker compose -f docker-compose.prod.yml exec db \
  psql -U "$POSTGRES_USER" "$POSTGRES_DB"
```

Полезные команды в psql:

```sql
\dt
\d users
SELECT * FROM users LIMIT 5;
```

## 6) Типовые SQL-запросы

Общие:

```sql
-- Список таблиц
\dt

-- Количество записей по ключевым таблицам
SELECT 'users' AS table, COUNT(*) FROM users
UNION ALL SELECT 'wallets', COUNT(*) FROM wallets
UNION ALL SELECT 'strategies', COUNT(*) FROM strategies
UNION ALL SELECT 'trades', COUNT(*) FROM trades
UNION ALL SELECT 'subscriptions', COUNT(*) FROM subscriptions;
```

Пользователи и кошельки:

```sql
-- Последние 20 пользователей
SELECT id, telegram_id, username, created_at
FROM users
ORDER BY created_at DESC
LIMIT 20;

-- Пользователь + кошелёк
SELECT u.id, u.telegram_id, u.username, w.wallet_type, w.address, w.created_at
FROM users u
LEFT JOIN wallets w ON w.user_id = u.id
ORDER BY u.id DESC
LIMIT 20;
```

Стратегии:

```sql
-- Стратегии пользователя (по telegram_id)
SELECT s.id, s.name, s.asset, s.timeframe, s.status, s.created_at
FROM strategies s
JOIN users u ON u.id = s.user_id
WHERE u.telegram_id = 123456789
ORDER BY s.created_at DESC;

-- Топ активных стратегий
SELECT id, name, asset, timeframe, status
FROM strategies
WHERE status = 'active'
ORDER BY updated_at DESC
LIMIT 20;
```

Трейды:

```sql
-- Последние 50 трейдов
SELECT id, user_id, strategy_id, asset, side, action, pnl, pnl_pct, created_at
FROM trades
ORDER BY created_at DESC
LIMIT 50;

-- Трейды пользователя (по telegram_id)
SELECT t.id, t.asset, t.side, t.action, t.pnl, t.pnl_pct, t.created_at
FROM trades t
JOIN users u ON u.id = t.user_id
WHERE u.telegram_id = 123456789
ORDER BY t.created_at DESC
LIMIT 50;
```

Подписки и маркетплейс:

```sql
-- Активные подписки
SELECT id, subscriber_id, pricing_id, status, started_at, expires_at
FROM subscriptions
WHERE status = 'active'
ORDER BY started_at DESC
LIMIT 50;

-- Подписки пользователя (по telegram_id)
SELECT s.id, s.status, s.started_at, s.expires_at, s.stars_paid
FROM subscriptions s
JOIN users u ON u.id = s.subscriber_id
WHERE u.telegram_id = 123456789
ORDER BY s.started_at DESC;
```

Начисления и баллы:

```sql
-- Последние начисления создателям
SELECT id, creator_id, strategy_id, total_stars, creator_stars, platform_stars, created_at
FROM creator_earnings
ORDER BY created_at DESC
LIMIT 50;

-- Последние операции по баллам
SELECT user_id, amount, reason, description, created_at
FROM points_ledger
ORDER BY created_at DESC
LIMIT 50;
```

Рефералы:

```sql
-- Последние рефералы
SELECT referrer_id, referee_id, is_qualified, created_at
FROM referrals
ORDER BY created_at DESC
LIMIT 50;
```

Соцсеть:

```sql
-- Последние посты
SELECT p.id, p.author_id, p.likes_count, p.comments_count, p.created_at
FROM posts p
ORDER BY p.created_at DESC
LIMIT 50;
```

## 7) Бэкап / восстановление

Бэкап:

```bash
docker compose -f docker-compose.prod.yml exec db \
  pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" > backup_$(date +%Y%m%d).sql
```

Восстановление:

```bash
cat backup_YYYYMMDD.sql | docker compose -f docker-compose.prod.yml exec -T db \
  psql -U "$POSTGRES_USER" "$POSTGRES_DB"
```

## 8) Доступ к БД в dev (если нужен)

В `docker-compose.yml` Postgres публикуется на `5432`:

```bash
psql "postgresql://trading:trading_password@localhost:5432/trading_bot"
```

## 9) Быстрые проверки

```bash
curl -s https://<YOUR_DOMAIN>/health
docker stats
df -h
```
