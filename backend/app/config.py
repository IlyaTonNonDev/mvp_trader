"""
Application configuration.

Settings loaded from environment variables (.env).
Constants hardcoded — they never change.

Target: production = Hyperliquid mainnet (real funds).
Testing: set USE_TESTNET=true or HL_API_URL to testnet — no code changes.
"""

from pydantic_settings import BaseSettings
from pydantic import Field, model_validator


# ---------------------------------------------------------------------------
# Hardcoded constants (never change, stored in code)
# ---------------------------------------------------------------------------

# Hyperliquid API URLs
MAINNET_API_URL = "https://api.hyperliquid.xyz"
TESTNET_API_URL = "https://api.hyperliquid-testnet.xyz"

# Arbitrum USDC (native, NOT bridged)
USDC_CONTRACT_ARBITRUM = "0xaf88d065e77c8cC2239327C5EDb3A432268e5831"

# Hyperliquid bridge contract on Arbitrum
HL_BRIDGE_CONTRACT_ARBITRUM = "0x2Df1c51E09aECF9cacB7bc98cB1742757f163dF7"

# Arbitrum chain ID
ARBITRUM_CHAIN_ID = 42161

# Hyperliquid L1 chain info (for EIP-712 signing)
HL_CHAIN_ID_HEX = "0xa4b1"

# Deposit monitoring interval (legacy, for generated wallets)
DEPOSIT_CHECK_INTERVAL_SECONDS = 15

# Minimum deposit
MIN_DEPOSIT_USD = 10

# HL balance check — notify user when main account balance increases (API-key wallets)
BALANCE_CHECK_INTERVAL_SECONDS = 300  # 5 min
MIN_DEPOSIT_INCREASE_USD = 1.0  # only notify if balance increased by at least this

# Hyperliquid withdraw fee
HL_WITHDRAW_FEE_USD = 1

# /optimize presets: one coin/timeframe for fair comparison (used when comparing preset strategies)
OPTIMIZE_PRESET_COIN = "BTC"
OPTIMIZE_PRESET_TIMEFRAME = "1h"

# Risk-on strategy: only on exceptional days (strong daily move)
RISK_ON_COIN = "BTC"
RISK_ON_DAILY_RETURN_THRESHOLD_PCT = 5.0  # |daily return| >= this % = exceptional day
RISK_ON_LEVERAGE_MIN = 25
RISK_ON_LEVERAGE_MAX = 50
RISK_ON_POSITION_SIZE_PCT_DEFAULT = 5.0

# Prompts pricing
FREE_PROMPTS_PER_USER = 3
PROMPT_PRICE_STARS = 50  # ~$1 per paid prompt
LLM_MODEL = "gpt-4o-mini"

# Prompt packs — (prompts, price_stars, label)
# Base price: 50 stars per prompt
# Discounts: 5→10%, 10→20%, 25→30%, 50→40%
PROMPT_PACKS = [
    {"id": "pack_1",  "prompts": 1,  "price": 50,   "label": "1 промпт",    "discount": 0},
    {"id": "pack_5",  "prompts": 5,  "price": 225,  "label": "5 промптов",   "discount": 10},
    {"id": "pack_10", "prompts": 10, "price": 400,  "label": "10 промптов",  "discount": 20},
    {"id": "pack_25", "prompts": 25, "price": 875,  "label": "25 промптов",  "discount": 30},
    {"id": "pack_50", "prompts": 50, "price": 1500, "label": "50 промптов",  "discount": 40},
]


# ---------------------------------------------------------------------------
# Settings from .env
# ---------------------------------------------------------------------------

class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # App
    APP_ENV: str = Field(default="development")
    APP_SECRET_KEY: str = Field(default="")  # Fernet key
    APP_PUBLIC_URL: str = Field(default="", description="Public base URL for links from bot (e.g. https://app.example.com) for builder fee page")

    # Database
    DATABASE_URL: str = Field(
        default="postgresql+asyncpg://trading:trading_password@db:5432/trading_bot"
    )
    REDIS_URL: str = Field(default="redis://redis:6379/0")

    # Telegram
    TELEGRAM_BOT_TOKEN: str = Field(default="")
    TMA_URL: str = Field(default="")
    TELEGRAM_WEBHOOK_URL: str = Field(default="")
    TELEGRAM_WEBHOOK_SECRET: str = Field(default="")

    # Hyperliquid (production = mainnet; for tests set USE_TESTNET=true)
    HL_API_URL: str = Field(default=MAINNET_API_URL)
    USE_TESTNET: bool = Field(default=False, description="If True, use testnet API and show testnet UI (faucet, etc.)")
    HL_BUILDER_ADDRESS: str = Field(default="", description="Builder address for fee; builder account must have >= 100 USDC in perps (HL requirement)")
    WALLETCONNECT_PROJECT_ID: str = Field(default="", description="For builder fee sign via WC (cloud.walletconnect.com)")

    # Arbitrum RPC
    ARBITRUM_RPC_URL: str = Field(default="")

    # OpenAI API
    OPENAI_API_KEY: str = Field(default="")

    # Fees & Subscriptions
    PLATFORM_SHARE_PCT: int = Field(default=30)
    CREATOR_SHARE_PCT: int = Field(default=70)

    @model_validator(mode="after")
    def use_testnet_url_when_requested(self):
        """When USE_TESTNET=true, force HL_API_URL to testnet (no code changes for test runs)."""
        if self.USE_TESTNET:
            self.HL_API_URL = TESTNET_API_URL
        return self

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }


settings = Settings()
