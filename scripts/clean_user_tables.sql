-- Очистка содержимого таблиц, связанных с пользователями.
-- ВНИМАНИЕ: удаляет всех пользователей, кошельки, стратегии, сделки, подписки.
-- Запуск на сервере:
--   cat scripts/clean_user_tables.sql | docker compose -f docker-compose.prod.yml exec -T db psql -U trading trading_bot
-- Или из psql: \i scripts/clean_user_tables.sql
--
-- Если есть таблицы ивента (quests, user_quests, points_ledger, referrals), выполните до этого:
--   TRUNCATE TABLE points_ledger, user_quests, referrals, quests RESTART IDENTITY CASCADE;

-- Порядок: дочерние таблицы, затем users
TRUNCATE TABLE
  trades,
  subscriptions,
  strategies,
  risk_on_log,
  wallets,
  prompt_usages,
  users
RESTART IDENTITY CASCADE;
