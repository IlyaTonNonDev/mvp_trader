-- Миграции для обновлённой БД (Risk-on + подписки)
-- Запуск на сервере: cat scripts/migrate_risk_on.sql | docker compose -f docker-compose.prod.yml exec -T db psql -U trading trading_bot

-- Подписки: новая схема (30 дней бесплатно)
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS source_strategy_id INTEGER REFERENCES strategies(id) ON DELETE SET NULL;
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS subscription_type VARCHAR(20) DEFAULT 'free';
DO $$ BEGIN ALTER TABLE subscriptions ALTER COLUMN pricing_id DROP NOT NULL; EXCEPTION WHEN undefined_column THEN NULL; END $$;

-- Risk-on: колонки в users и таблица risk_on_log
ALTER TABLE users ADD COLUMN IF NOT EXISTS risk_on_enabled BOOLEAN DEFAULT FALSE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS risk_on_position_size_pct DOUBLE PRECISION;

CREATE TABLE IF NOT EXISTS risk_on_log (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    traded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    coin VARCHAR(20) NOT NULL,
    side VARCHAR(10) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_risk_on_log_user_id ON risk_on_log(user_id);
