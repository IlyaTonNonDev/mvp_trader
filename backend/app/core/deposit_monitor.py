"""
Deposit monitor — watches for incoming USDC on Arbitrum and auto-bridges to Hyperliquid.

Flow:
1. Background task runs every DEPOSIT_CHECK_INTERVAL_SECONDS
2. For each generated wallet: check USDC balance on Arbitrum via RPC
3. If balance > 0: approve USDC spending (if needed) + call bridge deposit
4. Notify user via Telegram

This only works for Variant A (generated wallets) where the bot has the private key.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import structlog
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import (
    settings,
    USDC_CONTRACT_ARBITRUM,
    HL_BRIDGE_CONTRACT_ARBITRUM,
    DEPOSIT_CHECK_INTERVAL_SECONDS,
    MIN_DEPOSIT_USD,
)
from app.models.user import User
from app.models.wallet import Wallet
from app.core.wallet_manager import decrypt_private_key
from app.core.hyperliquid import approve_builder_fee
from app.db.session import async_session_factory

if TYPE_CHECKING:
    from aiogram import Bot

logger = structlog.get_logger()

# USDC has 6 decimals on Arbitrum
USDC_DECIMALS = 6

# Minimal ERC-20 ABI for balanceOf + approve + transfer
ERC20_ABI = [
    {
        "constant": True,
        "inputs": [{"name": "_owner", "type": "address"}],
        "name": "balanceOf",
        "outputs": [{"name": "balance", "type": "uint256"}],
        "type": "function",
    },
    {
        "constant": False,
        "inputs": [
            {"name": "_spender", "type": "address"},
            {"name": "_value", "type": "uint256"},
        ],
        "name": "approve",
        "outputs": [{"name": "", "type": "bool"}],
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [
            {"name": "_owner", "type": "address"},
            {"name": "_spender", "type": "address"},
        ],
        "name": "allowance",
        "outputs": [{"name": "", "type": "uint256"}],
        "type": "function",
    },
    {
        "constant": False,
        "inputs": [
            {"name": "_to", "type": "address"},
            {"name": "_value", "type": "uint256"},
        ],
        "name": "transfer",
        "outputs": [{"name": "", "type": "bool"}],
        "type": "function",
    },
]


def _get_web3() -> Web3 | None:
    """Get Web3 instance connected to Arbitrum RPC."""
    if not settings.ARBITRUM_RPC_URL:
        logger.warning("ARBITRUM_RPC_URL not set, deposit monitoring disabled")
        return None

    w3 = Web3(Web3.HTTPProvider(settings.ARBITRUM_RPC_URL))
    w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)

    if not w3.is_connected():
        logger.error("Cannot connect to Arbitrum RPC")
        return None

    return w3


def check_usdc_balance(w3: Web3, address: str) -> float:
    """
    Check USDC balance on Arbitrum for an address.

    Returns:
        Balance in USD (float).
    """
    try:
        usdc = w3.eth.contract(
            address=Web3.to_checksum_address(USDC_CONTRACT_ARBITRUM),
            abi=ERC20_ABI,
        )
        raw_balance = usdc.functions.balanceOf(
            Web3.to_checksum_address(address)
        ).call()
        return raw_balance / (10 ** USDC_DECIMALS)
    except Exception as e:
        logger.error("Failed to check USDC balance", address=address[:10], error=str(e))
        return 0.0


async def bridge_deposit(
    w3: Web3,
    private_key_hex: str,
    address: str,
    amount_raw: int,
) -> str | None:
    """
    Bridge USDC from Arbitrum to Hyperliquid L1.

    Steps:
    1. Check allowance for bridge contract
    2. If insufficient — approve
    3. Call bridge deposit function

    Returns:
        Transaction hash or None on failure.
    """
    try:
        usdc = w3.eth.contract(
            address=Web3.to_checksum_address(USDC_CONTRACT_ARBITRUM),
            abi=ERC20_ABI,
        )
        bridge_addr = Web3.to_checksum_address(HL_BRIDGE_CONTRACT_ARBITRUM)
        user_addr = Web3.to_checksum_address(address)

        # Check allowance
        allowance = usdc.functions.allowance(user_addr, bridge_addr).call()
        if allowance < amount_raw:
            # Approve bridge to spend USDC
            approve_tx = usdc.functions.approve(
                bridge_addr, 2**256 - 1
            ).build_transaction({
                "from": user_addr,
                "nonce": w3.eth.get_transaction_count(user_addr),
                "gas": 100_000,
                "gasPrice": w3.eth.gas_price,
            })
            signed = w3.eth.account.sign_transaction(approve_tx, private_key_hex)
            tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
            w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
            logger.info("USDC approved for bridge", address=address[:10])

        # Bridge deposit: send USDC to the HL bridge contract; HL credits the sender in ~1 min
        transfer_tx = usdc.functions.transfer(
            bridge_addr, amount_raw
        ).build_transaction({
            "from": user_addr,
            "nonce": w3.eth.get_transaction_count(user_addr),
            "gas": 150_000,
            "gasPrice": w3.eth.gas_price,
        })
        signed = w3.eth.account.sign_transaction(transfer_tx, private_key_hex)
        tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
        w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
        logger.info(
            "USDC sent to bridge",
            address=address[:10],
            amount=amount_raw / (10 ** USDC_DECIMALS),
            tx_hash=tx_hash.hex(),
        )
        return tx_hash.hex()

    except Exception as e:
        logger.error("Bridge deposit failed", address=address[:10], error=str(e))
        return None


async def monitor_deposits_loop(bot: "Bot" | None = None) -> None:
    """
    Main deposit monitoring loop.

    Runs forever, checking all generated wallets for incoming USDC.
    """
    logger.info("Starting deposit monitor loop")

    while True:
        try:
            w3 = _get_web3()
            if not w3:
                await asyncio.sleep(DEPOSIT_CHECK_INTERVAL_SECONDS * 4)
                continue

            async with async_session_factory() as session:
                # Get all generated wallets
                result = await session.execute(
                    select(Wallet).where(Wallet.wallet_type == "generated")
                )
                wallets = result.scalars().all()

                for wallet in wallets:
                    balance = check_usdc_balance(w3, wallet.address)

                    if balance >= MIN_DEPOSIT_USD:
                        logger.info(
                            "Deposit detected!",
                            address=wallet.address[:10],
                            amount_usd=balance,
                            user_id=wallet.user_id,
                        )

                        # Decrypt key and bridge
                        pk = decrypt_private_key(wallet.encrypted_key)

                        amount_raw = int(balance * (10 ** USDC_DECIMALS))
                        result = await bridge_deposit(
                            w3, pk.get_secret_value(), wallet.address, amount_raw,
                        )

                        # Auto-approve builder fee (one-time)
                        if not wallet.builder_approved:
                            try:
                                approve_builder_fee(pk)
                                wallet.builder_approved = True
                                await session.commit()
                                logger.info("Builder fee auto-approved", user_id=wallet.user_id)
                            except Exception as e:
                                logger.warning("Builder fee approval failed", error=str(e))

                        # Notify user
                        if bot and result:
                            user_result = await session.execute(
                                select(User).where(User.id == wallet.user_id)
                            )
                            user = user_result.scalar_one_or_none()
                            if user:
                                try:
                                    await bot.send_message(
                                        user.telegram_id,
                                        f"✅ <b>Депозит обнаружен!</b>\n\n"
                                        f"💰 Сумма: <b>${balance:.2f}</b>\n"
                                        f"🔄 Перевод на Hyperliquid...\n\n"
                                        f"Средства появятся через ~1-2 мин.",
                                        parse_mode="HTML",
                                    )
                                except Exception as e:
                                    logger.error("Failed to notify user", error=str(e))

        except Exception as e:
            logger.error("Deposit monitor error", error=str(e))

        await asyncio.sleep(DEPOSIT_CHECK_INTERVAL_SECONDS)
