"""
Telegram Stars payments for prompt packs.

Flow:
1. User has 3 free prompts (free_prompts_remaining in User model)
2. When free prompts run out, bot suggests buying a pack
3. /buy — shows prompt packs with volume discounts
4. User selects pack → Telegram Stars invoice
5. On successful_payment → prompts credited to user
"""

from __future__ import annotations

import structlog
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import (
    Message,
    CallbackQuery,
    LabeledPrice,
    PreCheckoutQuery,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import PROMPT_PACKS, PROMPT_PRICE_STARS
from app.models.user import User

logger = structlog.get_logger()
router = Router()


def _packs_keyboard():
    """Build inline keyboard with prompt pack options."""
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

    buttons = []
    for pack in PROMPT_PACKS:
        discount_text = f" (-{pack['discount']}%)" if pack['discount'] > 0 else ""
        per_prompt = pack['price'] / pack['prompts']
        text = f"💎 {pack['label']} — {pack['price']}⭐{discount_text}"
        buttons.append([
            InlineKeyboardButton(
                text=text,
                callback_data=f"buy_pack:{pack['id']}",
            )
        ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def _get_pack_by_id(pack_id: str) -> dict | None:
    """Find pack config by ID."""
    for pack in PROMPT_PACKS:
        if pack["id"] == pack_id:
            return pack
    return None


# ── /buy command ─────────────────────────────────────────────────

@router.message(Command("buy"))
async def cmd_buy(message: Message, session: AsyncSession):
    """Show available prompt packs."""
    result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user:
        await message.answer("❌ Сначала выполните /start")
        return

    text = (
        "🛒 <b>Магазин промптов</b>\n\n"
        f"📝 У вас: <b>{user.free_prompts_remaining} промптов</b>\n\n"
        "Промпты нужны для создания стратегий (/strategy — 1 промпт) "
        "и AI-оптимизации (/optimize — 3 промпта).\n\n"
        "<b>Выберите пакет:</b>\n"
        f"• Базовая цена: {PROMPT_PRICE_STARS}⭐ за 1 промпт\n"
        "• Чем больше пакет — тем больше скидка!\n"
    )

    await message.answer(text, parse_mode="HTML", reply_markup=_packs_keyboard())


# ── Pack selection callback ──────────────────────────────────────

@router.callback_query(F.data.startswith("buy_pack:"))
async def cb_buy_pack(callback: CallbackQuery, session: AsyncSession):
    """Handle pack selection — send Telegram Stars invoice."""
    pack_id = callback.data.split(":")[1]
    pack = _get_pack_by_id(pack_id)

    if not pack:
        await callback.answer("❌ Пакет не найден", show_alert=True)
        return

    await callback.answer()

    discount_text = f" (скидка {pack['discount']}%)" if pack['discount'] > 0 else ""
    per_prompt = round(pack['price'] / pack['prompts'], 1)

    await callback.message.answer_invoice(
        title=f"Пакет: {pack['label']}",
        description=(
            f"{pack['prompts']} промптов для создания стратегий\n"
            f"Цена за промпт: {per_prompt}⭐{discount_text}"
        ),
        payload=f"prompt_pack:{pack['id']}",
        currency="XTR",  # Telegram Stars
        prices=[LabeledPrice(label=pack['label'], amount=pack['price'])],
    )


# ── Quick buy (called when user runs out of prompts) ────────────

async def send_prompt_invoice(message: Message) -> None:
    """
    Show pack selection when user is out of prompts.

    Called from strategy/optimize handlers when prompts = 0.
    """
    text = (
        "💎 <b>Промпты закончились!</b>\n\n"
        "Купите пакет промптов со скидкой:\n"
    )
    await message.answer(text, parse_mode="HTML", reply_markup=_packs_keyboard())


# ── Pre-checkout & payment handlers ─────────────────────────────

@router.pre_checkout_query()
async def on_pre_checkout(query: PreCheckoutQuery):
    """
    Handle pre-checkout — always approve.

    Telegram requires us to respond within 10 seconds.
    """
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def on_successful_payment(message: Message, session: AsyncSession):
    """
    Handle successful Stars payment — credit prompts to user.
    """
    payment = message.successful_payment
    payload = payment.invoice_payload  # e.g. "prompt_pack:pack_10"

    logger.info(
        "Payment received",
        telegram_payment_id=payment.telegram_payment_charge_id,
        amount=payment.total_amount,
        currency=payment.currency,
        user_id=message.from_user.id,
        payload=payload,
    )

    # Determine how many prompts to credit
    prompts_to_add = 1  # default fallback

    if payload.startswith("prompt_pack:"):
        pack_id = payload.split(":")[1]
        pack = _get_pack_by_id(pack_id)
        if pack:
            prompts_to_add = pack["prompts"]
    elif payload == "prompt_payment":
        # Legacy single prompt payment
        prompts_to_add = 1

    # Credit prompts to user
    result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = result.scalar_one_or_none()

    if user:
        user.free_prompts_remaining += prompts_to_add
        await session.commit()

        await message.answer(
            f"✅ <b>Оплата прошла!</b>\n\n"
            f"➕ Начислено: <b>{prompts_to_add} промптов</b>\n"
            f"📝 Всего: <b>{user.free_prompts_remaining} промптов</b>\n\n"
            "Используйте /strategy или /optimize для создания стратегий!",
            parse_mode="HTML",
        )
    else:
        await message.answer(
            "✅ Оплата прошла! Выполните /start для активации.",
        )
