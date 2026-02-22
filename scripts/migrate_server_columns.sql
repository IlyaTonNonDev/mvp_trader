-- Добавить недостающие колонки на сервере (если бот падает с "column does not exist").
-- Запуск на сервере из /opt/trading-bot:
--   cat scripts/migrate_server_columns.sql | docker compose -f docker-compose.prod.yml exec -T db psql -U trading trading_bot

-- subscriptions (нужны для subscription_worker и подписок)
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS source_strategy_id INTEGER REFERENCES strategies(id) ON DELETE SET NULL;
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS subscription_type VARCHAR(20) DEFAULT 'free';

-- users (risk-on, нужны для /start и всех хендлеров)
ALTER TABLE users ADD COLUMN IF NOT EXISTS risk_on_enabled BOOLEAN DEFAULT FALSE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS risk_on_position_size_pct DOUBLE PRECISION;

-- wallets (builder fee и баланс — при загрузке user.wallet на /start)
ALTER TABLE wallets ADD COLUMN IF NOT EXISTS builder_approved BOOLEAN DEFAULT FALSE;
ALTER TABLE wallets ADD COLUMN IF NOT EXISTS builder_signer_address VARCHAR(42);
ALTER TABLE wallets ADD COLUMN IF NOT EXISTS last_balance_usd DOUBLE PRECISION;
ALTER TABLE wallets ADD COLUMN IF NOT EXISTS last_balance_checked_at TIMESTAMPTZ;

-- risk_on_log (таблица для лога risk-on сделок)
CREATE TABLE IF NOT EXISTS risk_on_log (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    traded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    coin VARCHAR(20) NOT NULL,
    side VARCHAR(10) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_risk_on_log_user_id ON risk_on_log(user_id);
