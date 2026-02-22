"""
Portfolio handlers — balance, positions, price, withdraw.

Commands:
- /balance or callback "balance" — show HL balance
- /price <coin> — show current price
- callback "positions" — show open positions
- callback "deposit" — show deposit address
- callback "withdraw" — initiate withdrawal
"""

from __future__ import annotations

import asyncio
import structlog
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.user import User
from app.core import hyperliquid as hl
from app.core.indicators import get_coin_indicators
from app.core.volatility import (
    get_top_volatile_assets,
    format_volatility_message,
    DEFAULT_TIMEFRAMES,
)
from app.core.wallet_manager import decrypt_private_key, format_address_short
from app.bot.keyboards import wallet_keyboard, back_to_menu_keyboard

logger = structlog.get_logger()
router = Router()


class WithdrawStates(StatesGroup):
    """FSM states for withdrawal flow."""
    waiting_for_amount = State()
    waiting_for_address = State()


async def _get_user_with_wallet(session: AsyncSession, telegram_id: int) -> User | None:
    """Helper: get user with wallet loaded."""
    result = await session.execute(
        select(User).where(User.telegram_id == telegram_id)
    )
    return result.scalar_one_or_none()


async def _wallet_keyboard_for_user(
    session: AsyncSession,
    user_id: int,
    wallet_type: str | None = None,
    show_sign_builder_wc: bool = False,
):
    return wallet_keyboard(
        show_claim_testnet=settings.USE_TESTNET,
        show_change_main_address=(wallet_type == "api_key"),
        show_sign_builder_wc=show_sign_builder_wc,
    )


def _show_wc_builder(user) -> bool:
    return bool(
        user.wallet
        and user.wallet.wallet_type == "api_key"
        and not user.wallet.builder_approved
        and settings.HL_BUILDER_ADDRESS
        and (settings.APP_PUBLIC_URL or settings.WALLETCONNECT_PROJECT_ID)
    )


# ── /volatility command ───────────────────────────────────────────


@router.message(Command("volatility"), F.text)
@router.message(Command("vol"), F.text)
async def cmd_volatility(message: Message):
    """Handle /volatility [timeframe] — top volatile assets by ATR% (15m, 1h, 4h)."""
    parts = message.text.split()
    timeframes = DEFAULT_TIMEFRAMES
    if len(parts) >= 2:
        tf = parts[1].strip().lower()
        if tf in ("15m", "30m", "1h", "4h", "1d", "5m"):
            timeframes = [tf]
        else:
            await message.answer(
                "📊 <b>/volatility</b> — рейтинг по волатильности (ATR% за 7 дней).\n\n"
                "Без аргументов: 15m, 1h, 4h.\n"
                "Или укажи таймфрейм: <code>/volatility 1h</code>",
                parse_mode="HTML",
            )
            return

    await message.answer("⏳ Считаю волатильность по таймфреймам…")
    try:
        data = await asyncio.to_thread(
            get_top_volatile_assets,
            timeframes=timeframes,
        )
        text = format_volatility_message(data)
        await message.answer(text, parse_mode="HTML")
    except Exception as e:
        logger.exception("Volatility command failed", error=str(e))
        await message.answer(f"❌ Ошибка: {str(e)[:200]}")


# ── /indicators command ───────────────────────────────────────────


@router.message(Command("indicators"))
async def cmd_indicators(message: Message):
    """Handle /indicators <coin> [timeframe] — show technical indicators."""
    parts = message.text.split()
    if len(parts) < 2:
        await message.answer(
            "📊 Использование: <code>/indicators BTC</code>\n"
            "Или: <code>/indicators ETH 4h</code>\n\n"
            "Таймфреймы: 1m, 5m, 15m, 30m, 1h, 4h, 1d",
            parse_mode="HTML",
        )
        return

    coin = parts[1].upper()
    timeframe = parts[2] if len(parts) > 2 else "1h"

    await message.answer("⏳ Загружаю индикаторы...")

    try:
        result = await asyncio.to_thread(get_coin_indicators, coin, timeframe)
    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)[:200]}")
        return

    if result["price"] is None:
        await message.answer(f"❌ Монета <b>{coin}</b> не найдена.", parse_mode="HTML")
        return

    ind = result["indicators"]

    # Format key indicators
    lines = [
        f"📊 <b>{coin}</b> ({timeframe})\n",
        f"💰 Цена: <b>${result['price']:,.2f}</b>\n",
    ]

    # RSI
    rsi = ind.get("RSI_14")
    if rsi is not None:
        rsi_emoji = "🟢" if rsi < 30 else "🔴" if rsi > 70 else "⚪"
        lines.append(f"{rsi_emoji} RSI(14): <b>{rsi:.1f}</b>")

    # EMA
    ema21 = ind.get("EMA_21")
    ema55 = ind.get("EMA_55")
    if ema21:
        lines.append(f"📈 EMA(21): {ema21:,.2f}")
    if ema55:
        lines.append(f"📈 EMA(55): {ema55:,.2f}")

    # MACD
    macd_keys = [k for k in ind if k.startswith("MACD_")]
    macdh_keys = [k for k in ind if k.startswith("MACDh_")]
    if macd_keys:
        macd_val = ind[macd_keys[0]]
        if macd_val is not None:
            lines.append(f"📉 MACD: {macd_val:,.2f}")
    if macdh_keys:
        hist_val = ind[macdh_keys[0]]
        if hist_val is not None:
            hist_emoji = "🟢" if hist_val > 0 else "🔴"
            lines.append(f"{hist_emoji} MACD Hist: {hist_val:,.2f}")

    # Bollinger Bands
    bbl_keys = [k for k in ind if k.startswith("BBL_")]
    bbu_keys = [k for k in ind if k.startswith("BBU_")]
    if bbl_keys and bbu_keys:
        bbl = ind[bbl_keys[0]]
        bbu = ind[bbu_keys[0]]
        if bbl is not None and bbu is not None:
            lines.append(f"📊 BB: {bbl:,.2f} — {bbu:,.2f}")

    # ATR
    atr = ind.get("ATR_14")
    if atr is not None:
        lines.append(f"📏 ATR(14): {atr:,.2f}")

    # Supertrend
    st_keys = [k for k in ind if k.startswith("SUPERTd_")]
    if st_keys:
        st_val = ind[st_keys[0]]
        if st_val is not None:
            st_dir = "🟢 UP" if st_val > 0 else "🔴 DOWN"
            lines.append(f"🔀 Supertrend: {st_dir}")

    await message.answer("\n".join(lines), parse_mode="HTML")


# ── /price command ───────────────────────────────────────────────


@router.message(Command("price"))
async def cmd_price(message: Message):
    """Handle /price <coin> — show current price."""
    parts = message.text.split()
    if len(parts) < 2:
        await message.answer(
            "📊 Использование: <code>/price BTC</code>\n"
            "Или: <code>/price ETH</code>",
            parse_mode="HTML",
        )
        return

    coin = parts[1].upper()
    price = await asyncio.to_thread(hl.get_price, coin)

    if price is None:
        await message.answer(f"❌ Монета <b>{coin}</b> не найдена на Hyperliquid.", parse_mode="HTML")
        return

    await message.answer(
        f"📊 <b>{coin}</b>\n\n"
        f"💰 Цена: <b>${price:,.2f}</b>",
        parse_mode="HTML",
    )


# ── /balance command ─────────────────────────────────────────────


@router.message(Command("balance"))
async def cmd_balance(message: Message, session: AsyncSession):
    """Handle /balance — show HL account balance."""
    user = await _get_user_with_wallet(session, message.from_user.id)

    if not user or not user.wallet:
        await message.answer("❌ Кошелёк не найден. Нажмите /start")
        return

    await _show_balance(message, session, user)


@router.callback_query(F.data == "balance")
async def cb_balance(callback: CallbackQuery, session: AsyncSession):
    """Callback: show balance."""
    await callback.answer()
    user = await _get_user_with_wallet(session, callback.from_user.id)

    if not user or not user.wallet:
        await callback.message.answer("❌ Кошелёк не найден. Нажмите /start")
        return

    await callback.message.edit_text("⏳ Загружаю баланс...", parse_mode="HTML")

    balance = await asyncio.to_thread(hl.get_balance, user.wallet.address)
    text = (
        "💼 <b>Баланс Hyperliquid</b>\n\n"
        f"💰 Аккаунт: <b>${balance['account_value']:,.2f}</b>\n"
        f"📊 В позициях: <b>${balance['total_margin_used']:,.2f}</b>\n"
        f"✅ Свободно: <b>${balance['free_balance']:,.2f}</b>\n"
    )
    await callback.message.edit_text(
        text, parse_mode="HTML",
        reply_markup=await _wallet_keyboard_for_user(session, user.id, user.wallet.wallet_type if user.wallet else None, show_sign_builder_wc=_show_wc_builder(user)),
    )


async def _show_balance(message: Message, session: AsyncSession, user: User):
    """Show balance as a new message."""
    balance = await asyncio.to_thread(hl.get_balance, user.wallet.address)
    text = (
        "💼 <b>Баланс Hyperliquid</b>\n\n"
        f"💰 Аккаунт: <b>${balance['account_value']:,.2f}</b>\n"
        f"📊 В позициях: <b>${balance['total_margin_used']:,.2f}</b>\n"
        f"✅ Свободно: <b>${balance['free_balance']:,.2f}</b>\n"
    )
    await message.answer(
        text, parse_mode="HTML",
        reply_markup=await _wallet_keyboard_for_user(session, user.id, user.wallet.wallet_type if user.wallet else None, show_sign_builder_wc=_show_wc_builder(user)),
    )


# ── Positions ─────────────────────────────────────────────────────


def _format_positions(positions: list[dict]) -> str:
    """Format positions list into HTML text."""
    if not positions:
        return "📊 <b>Позиции</b>\n\nНет открытых позиций."

    total_pnl = sum(p["unrealized_pnl"] for p in positions)
    total_emoji = "📈" if total_pnl >= 0 else "📉"

    lines = [
        "📊 <b>Открытые позиции</b>\n",
        f"{total_emoji} <b>Общий P&L: ${total_pnl:+,.2f}</b>\n",
    ]
    for p in positions:
        side = "🟢 LONG" if p["size"] > 0 else "🔴 SHORT"
        pnl_emoji = "📈" if p["unrealized_pnl"] >= 0 else "📉"
        entry = p["entry_price"]
        pnl = p["unrealized_pnl"]
        # Calculate P&L percentage
        notional = abs(p["size"]) * entry if entry else 0
        pnl_pct = (pnl / notional * 100) if notional else 0
        lines.append(
            f"\n{side} <b>{p['coin']}</b>\n"
            f"  Размер: {abs(p['size']):.4f}\n"
            f"  Вход: ${entry:,.2f}\n"
            f"  {pnl_emoji} P&L: ${pnl:+,.2f} ({pnl_pct:+.2f}%)\n"
            f"  Плечо: {p['leverage']:.0f}x"
        )
    return "\n".join(lines)


@router.message(Command("positions"))
async def cmd_positions(message: Message, session: AsyncSession):
    """Handle /positions — show open positions."""
    user = await _get_user_with_wallet(session, message.from_user.id)

    if not user or not user.wallet:
        await message.answer("❌ Кошелёк не найден. Нажмите /start")
        return

    positions = await asyncio.to_thread(hl.get_open_positions, user.wallet.address)
    text = _format_positions(positions)
    await message.answer(
        text, parse_mode="HTML",
        reply_markup=await _wallet_keyboard_for_user(session, user.id, user.wallet.wallet_type if user.wallet else None, show_sign_builder_wc=_show_wc_builder(user)),
    )


@router.callback_query(F.data == "positions")
async def cb_positions(callback: CallbackQuery, session: AsyncSession):
    """Show open positions."""
    user = await _get_user_with_wallet(session, callback.from_user.id)

    if not user or not user.wallet:
        await callback.answer("❌ Кошелёк не найден", show_alert=True)
        return

    await callback.answer()
    # Show loading state immediately
    await callback.message.edit_text("⏳ Загружаю позиции...", parse_mode="HTML")

    positions = await asyncio.to_thread(hl.get_open_positions, user.wallet.address)
    text = _format_positions(positions)

    await callback.message.edit_text(
        text, parse_mode="HTML",
        reply_markup=await _wallet_keyboard_for_user(session, user.id, user.wallet.wallet_type if user.wallet else None, show_sign_builder_wc=_show_wc_builder(user)),
    )


# ── Deposit callback ─────────────────────────────────────────────


@router.callback_query(F.data == "deposit")
async def cb_deposit(callback: CallbackQuery, session: AsyncSession):
    """Show deposit instructions."""
    user = await _get_user_with_wallet(session, callback.from_user.id)

    if not user or not user.wallet:
        await callback.answer("❌ Кошелёк не найден", show_alert=True)
        return

    _app_url = "https://app.hyperliquid-testnet.xyz" if settings.USE_TESTNET else "https://app.hyperliquid.xyz"
    if user.wallet.wallet_type == "api_key":
        # Адрес основного аккаунта HL указан при подключении API ключа — пополняйте на него
        if settings.USE_TESTNET:
            text = (
                "📥 <b>Пополнение</b>\n\n"
                f"Отправьте <b>USDC тестнета</b> на адрес вашего аккаунта Hyperliquid:\n\n"
                f"<code>{user.wallet.address}</code>\n\n"
                f"🌐 <b>Сеть:</b> Arbitrum One (Testnet)\n"
                f"💵 <b>Токен:</b> USDC (testnet, native)"
            )
        else:
            text = (
                "📥 <b>Пополнение</b>\n\n"
                f"Отправьте <b>USDC</b> на адрес вашего аккаунта Hyperliquid:\n\n"
                f"<code>{user.wallet.address}</code>\n\n"
                f"🌐 <b>Сеть:</b> Arbitrum One\n"
                f"💵 <b>Токен:</b> USDC (native)"
            )
    else:
        if settings.USE_TESTNET:
            text = (
                "📥 <b>Пополнение</b>\n\n"
                f"Отправьте <b>USDC тестнета</b> на адрес:\n\n"
                f"<code>{user.wallet.address}</code>\n\n"
                f"🌐 <b>Сеть:</b> Arbitrum One (Testnet)\n"
                f"💵 <b>Токен:</b> USDC (testnet, native)\n"
                f"⚠️ <b>Минимум:</b> $10\n\n"
                f"Бот автоматически переведёт на Hyperliquid (~1-2 мин)."
            )
        else:
            text = (
                "📥 <b>Пополнение</b>\n\n"
                f"Отправьте <b>USDC</b> на адрес:\n\n"
                f"<code>{user.wallet.address}</code>\n\n"
                f"🌐 <b>Сеть:</b> Arbitrum One\n"
                f"💵 <b>Токен:</b> USDC (native)\n"
                f"⚠️ <b>Минимум:</b> $10\n\n"
                f"Бот автоматически переведёт на Hyperliquid (~1-2 мин)."
            )

    await callback.message.edit_text(
        text, parse_mode="HTML",
        reply_markup=await _wallet_keyboard_for_user(session, user.id, user.wallet.wallet_type if user.wallet else None, show_sign_builder_wc=_show_wc_builder(user)),
        disable_web_page_preview=True,
    )
    await callback.answer()


@router.callback_query(F.data == "claim_testnet_usdc")
async def cb_claim_testnet_usdc(callback: CallbackQuery, session: AsyncSession):
    """Show how to claim 1000 testnet USDC."""
    user = await _get_user_with_wallet(session, callback.from_user.id)
    if not user:
        await callback.answer("❌ Кошелёк не найден", show_alert=True)
        return
    text = (
        "🧪 <b>Claim 1000 Testnet USDC</b>\n\n"
        "1) Перейдите на кран Hyperliquid Testnet:\n"
        "https://app.hyperliquid-testnet.xyz/drip\n\n"
        "2) Нажмите <b>Connect Wallet</b> и подтвердите подключение.\n"
        "3) Кран попросит пополнить <b>10 USDC в мейннете</b>.\n"
        "4) Нажмите <b>Claim / Drip</b>.\n"
        "5) Дождитесь подтверждения — получите <b>1000 тестовых USDC</b>.\n\n"
        "После этого отправьте <b>USDC тестнета</b> на адрес бота через «Пополнить»."
    )
    await callback.message.edit_text(
        text, parse_mode="HTML",
        reply_markup=await _wallet_keyboard_for_user(session, user.id, user.wallet.wallet_type if user.wallet else None, show_sign_builder_wc=_show_wc_builder(user)),
        disable_web_page_preview=True,
    )
    await callback.answer()


# ── Withdraw callback ────────────────────────────────────────────


@router.callback_query(F.data == "withdraw")
async def cb_withdraw(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Start withdrawal flow."""
    user = await _get_user_with_wallet(session, callback.from_user.id)

    if not user or not user.wallet:
        await callback.answer("❌ Кошелёк не найден", show_alert=True)
        return

    _withdraw_app_url = "https://app.hyperliquid-testnet.xyz" if settings.USE_TESTNET else "https://app.hyperliquid.xyz"
    if user.wallet.wallet_type == "api_key":
        text = (
            "📤 <b>Вывод</b>\n\n"
            "Вы используете API ключ. Вывод через бота недоступен.\n\n"
            f"Выведите средства на <a href='{_withdraw_app_url}'>Hyperliquid</a>"
        )
        await callback.message.edit_text(
            text, parse_mode="HTML",
            reply_markup=await _wallet_keyboard_for_user(session, user.id, user.wallet.wallet_type if user.wallet else None, show_sign_builder_wc=_show_wc_builder(user)),
            disable_web_page_preview=True,
        )
        await callback.answer()
        return

    await callback.answer()
    # Show loading state immediately
    await callback.message.edit_text("⏳ Загружаю данные...", parse_mode="HTML")

    balance = await asyncio.to_thread(hl.get_balance, user.wallet.address)
    free = balance["free_balance"]

    text = (
        "📤 <b>Вывод средств</b>\n\n"
        f"✅ Свободно: <b>${free:,.2f}</b>\n"
        f"💸 Комиссия Hyperliquid: <b>$1</b>\n\n"
        f"Введите сумму для вывода (в USD):"
    )
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=back_to_menu_keyboard())
    await state.set_state(WithdrawStates.waiting_for_amount)
    await state.update_data(wallet_address=user.wallet.address)
    # callback already answered above


@router.message(WithdrawStates.waiting_for_amount)
async def process_withdraw_amount(message: Message, state: FSMContext):
    """Process withdrawal amount input."""
    try:
        amount = float(message.text.strip().replace("$", "").replace(",", ""))
    except ValueError:
        await message.answer("❌ Введите число. Например: <code>100</code>", parse_mode="HTML")
        return

    if amount < 2:  # $1 fee + at least $1
        await message.answer("❌ Минимальная сумма: $2 (комиссия вывода: $1)")
        return

    await state.update_data(amount=amount)

    data = await state.get_data()
    wallet_address = data.get("wallet_address", "")

    text = (
        "📤 <b>Куда вывести?</b>\n\n"
        f"Сумма: <b>${amount:,.2f}</b>\n\n"
        f"Введите Arbitrum-адрес получателя\n"
        f"(или отправьте <code>self</code> для вывода на свой адрес {format_address_short(wallet_address)}):"
    )
    await message.answer(text, parse_mode="HTML", reply_markup=back_to_menu_keyboard())
    await state.set_state(WithdrawStates.waiting_for_address)


@router.message(WithdrawStates.waiting_for_address)
async def process_withdraw_address(message: Message, state: FSMContext, session: AsyncSession):
    """Process withdrawal destination address."""
    data = await state.get_data()
    amount = data["amount"]
    wallet_address = data["wallet_address"]

    destination = message.text.strip()
    if destination.lower() == "self":
        destination = wallet_address

    # Validate address
    if not destination.startswith("0x") or len(destination) != 42:
        await message.answer("❌ Неверный адрес. Введите Ethereum-адрес (0x...)")
        return

    # Get user and decrypt key
    user = await _get_user_with_wallet(session, message.from_user.id)
    if not user or not user.wallet:
        await message.answer("❌ Ошибка. Нажмите /start")
        await state.clear()
        return

    try:
        pk = decrypt_private_key(user.wallet.encrypted_key)
        result = await asyncio.to_thread(hl.withdraw_to_arbitrum, pk, amount, destination)

        text = (
            "✅ <b>Вывод отправлен!</b>\n\n"
            f"💸 Сумма: <b>${amount:,.2f}</b>\n"
            f"📬 Адрес: <code>{destination}</code>\n"
            f"⏱ Ожидайте ~5 минут\n"
            f"💰 Комиссия HL: $1"
        )
        await message.answer(
            text, parse_mode="HTML",
            reply_markup=await _wallet_keyboard_for_user(session, user.id, user.wallet.wallet_type if user.wallet else None, show_sign_builder_wc=_show_wc_builder(user)),
        )
    except Exception as e:
        logger.error("Withdrawal failed in bot", error=str(e))
        await message.answer(
            f"❌ <b>Ошибка вывода:</b> {str(e)[:200]}",
            parse_mode="HTML",
            reply_markup=await _wallet_keyboard_for_user(session, user.id, user.wallet.wallet_type if user.wallet else None, show_sign_builder_wc=_show_wc_builder(user)),
        )

    await state.clear()
