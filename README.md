# GT Strat

**GT Strat** is an AI-powered trading bot for [Hyperliquid](https://hyperliquid.xyz) (perpetuals DEX). Users manage strategies and run automated trades via a Telegram bot and optional Mini App.

## Features

- **Strategies from natural language** — describe a strategy in plain text; the bot parses it into rules (entry/exit, risk) and runs backtests or live trading.
- **Preset strategies** — 10 ready-made strategies (RSI, MACD, Bollinger, MA crossover, ATR breakout, grid, momentum, Stoch+EMA, etc.); add as draft, backtest, or run live.
- **/optimize** — backtest all presets over 30 and 90 days, get top 5 by APR in one message; or use AI to optimize a custom strategy.
- **Risk-on** — optional extra strategy that runs only on “exceptional” days (large daily move on BTC): one trend-following position (long/short) with high leverage, once per day.
- **Wallet** — generated custodial wallet or connect your own Hyperliquid API key (trading-only).
- **Subscriptions** — 30-day free trial per strategy; paid tiers can be added later.

## Stack

- **Backend:** FastAPI, SQLAlchemy (async), Telegram (aiogram), Hyperliquid SDK, OpenAI for strategy parsing.
- **Frontend:** Telegram Mini App (React, Vite).
- **Infra:** PostgreSQL, Redis; mainnet by default, testnet via config.

## Quick start

- **Run locally:** see `backend/` and `frontend/` for dependencies; use `.env` from `.env.example`. Set `USE_TESTNET=true` for testnet.
- **Deploy:** see [DEPLOY.md](DEPLOY.md) for server setup, migrations, and env vars.
- **Tests:** `cd backend && pip install -r requirements.txt && pytest tests/ -v` (Python 3.9+).

## License

Proprietary / as specified in the repository.
