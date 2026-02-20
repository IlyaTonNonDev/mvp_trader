"""
Strategy creation handler.

Flow:
1. User sends /strategy or "Создать стратегию"
2. Bot asks for strategy description (natural language)
3. Check free prompts → if 0, send invoice
4. Send to LLM → get parsed strategy
5. Show result → ask for confirmation
6. On confirm → save to DB
"""

from __future__ import annotations

import asyncio
import html as html_mod
import re
import structlog
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.strategy import Strategy
from app.models.prompt_usage import PromptUsage
from app.models.subscription import Subscription
from app.core.subscription_service import create_free_subscription_for_strategy
from app.core.preset_strategies import (
    PRESET_STRATEGIES,
    get_preset_by_id,
    get_strategy_create_params,
)
from app.core.optimize_presets import (
    run_preset_optimize,
    format_optimize_top_message,
)
from app.config import OPTIMIZE_PRESET_COIN, OPTIMIZE_PRESET_TIMEFRAME
from app.core.strategy_parser import parse_strategy, format_strategy_for_display
from app.core.backtester import run_backtest, format_backtest_result
from app.core.strategy_optimizer import run_optimization, format_optimization_result
from app.core import hyperliquid as hl
from app.models.wallet import Wallet
from app.bot.handlers.payments import send_prompt_invoice
from app.config import FREE_PROMPTS_PER_USER

OPTIMIZE_PROMPT_COST = 3  # /optimize costs 3 prompts

logger = structlog.get_logger()
router = Router()


class StrategyStates(StatesGroup):
    """FSM states for strategy creation."""
    waiting_for_prompt = State()
    waiting_for_payment = State()
    waiting_for_confirmation = State()


class OptimizerStates(StatesGroup):
    """FSM states for strategy optimizer."""
    waiting_for_description = State()
    waiting_for_confirmation = State()


# ── Inline keyboards ────────────────────────────────────────────

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


HINT_MAP = {
    "h1": "вход когда RSI ниже 30",
    "h2": "вход когда RSI ниже 20",
    "h3": "вход когда цена ниже нижней полосы Боллинджера",
    "h4": "вход когда цена ниже SMA 200",
    "h5": "вход когда EMA 21 пересекает вверх EMA 55",
}


def _hint_keyboard(prompt: str) -> InlineKeyboardMarkup:
    """Inline keyboard with popular indicator suggestions."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📉 RSI < 30", callback_data="hint:h1"),
            InlineKeyboardButton(text="📊 RSI < 20", callback_data="hint:h2"),
        ],
        [
            InlineKeyboardButton(text="📈 Цена < Боллинджер", callback_data="hint:h3"),
        ],
        [
            InlineKeyboardButton(text="📏 Цена < SMA 200", callback_data="hint:h4"),
        ],
        [
            InlineKeyboardButton(text="🔀 EMA 21 x EMA 55", callback_data="hint:h5"),
        ],
    ])


def confirm_strategy_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📝 Черновик", callback_data="confirm_strategy"),
            InlineKeyboardButton(text="🚀 Сохранить и запустить", callback_data="confirm_strategy_activate"),
        ],
        [
            InlineKeyboardButton(text="✏️ Изменить", callback_data="edit_strategy"),
        ],
        [
            InlineKeyboardButton(text="📊 Бэктест 90д", callback_data="backtest:90"),
            InlineKeyboardButton(text="📊 Бэктест 30д", callback_data="backtest:30"),
        ],
        [
            InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_strategy"),
        ],
    ])


def _parse_optimize_request(text: str) -> tuple[str, str, int]:
    """Extract asset, timeframe, and days from user's optimize request. Returns (asset, timeframe, days)."""
    text_upper = text.upper()
    known_assets = [
        "BTC", "ETH", "SOL", "TON", "DOGE", "AVAX", "MATIC", "ARB",
        "OP", "LINK", "UNI", "AAVE", "XRP", "ADA", "DOT", "BNB",
        "ATOM", "FIL", "APT", "SUI", "SEI", "TIA", "JUP", "WLD",
        "WIF", "PEPE", "BONK", "INJ", "NEAR", "FTM", "RUNE", "MKR",
        "LDO", "ONDO", "ENA", "PENDLE", "STX", "TRX", "HYPE",
        "RENDER", "FET", "TAO", "RNDR", "PYTH", "JTO", "STRK",
    ]
    asset = "BTC"
    for a in known_assets:
        if a in text_upper:
            asset = a
            break
    if asset == "BTC" and "BTC" not in text_upper:
        token_match = re.search(r'\b([A-Z]{2,5})\b', text_upper)
        if token_match and token_match.group(1) not in {"FOR", "AND", "THE", "ДЛЯ", "ЗА"}:
            asset = token_match.group(1)
    timeframe = ""
    tf_patterns = {
        r"\b1\s*м[иі]н": "5m", r"\b1m\b": "5m",
        r"\b5\s*м[иі]н": "5m", r"\b5m\b": "5m",
        r"\b15\s*м[иі]н": "15m", r"\b15m\b": "15m",
        r"\b1\s*час": "1h", r"\b1h\b": "1h",
        r"\b4\s*час": "4h", r"\b4h\b": "4h",
        r"\bдневн": "1d", r"\b1d\b": "1d", r"\bdaily": "1d",
    }
    for pattern, tf in tf_patterns.items():
        if re.search(pattern, text, re.IGNORECASE):
            timeframe = tf
            break
    days = 90
    days_match = re.search(r"(\d+)\s*(?:дн|day|д\.)", text, re.IGNORECASE)
    if days_match:
        d = int(days_match.group(1))
        if 7 <= d <= 365:
            days = d
    if not timeframe:
        if days <= 7:
            timeframe = "15m"
        elif days <= 30:
            timeframe = "1h"
        elif days <= 90:
            timeframe = "4h"
        else:
            timeframe = "1d"
    return (asset, timeframe, days)


# ── /strategy command ────────────────────────────────────────────


@router.message(Command("strategy"))
async def cmd_strategy(message: Message, state: FSMContext, session: AsyncSession):
    """Start strategy creation. Supports inline: /strategy BTC лонг RSI < 30"""
    await state.clear()
    result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = result.scalar_one_or_none()

    if not user:
        await message.answer("❌ Сначала нажмите /start для создания аккаунта.")
        return

    # Check inline arguments
    raw_text = message.text or ""
    inline_args = raw_text.split(maxsplit=1)[1].strip() if len(raw_text.split(maxsplit=1)) > 1 else ""

    if inline_args and len(inline_args) >= 5:
        # User sent: /strategy BTC лонг RSI < 30 — go straight to parsing
        await state.set_state(StrategyStates.waiting_for_prompt)
        await state.update_data(inline_prompt=inline_args)
        # Trigger processing directly
        await _process_strategy_text(message, state, session, inline_args)
        return

    free = user.free_prompts_remaining
    text = (
        "🧠 <b>Создание стратегии</b>\n\n"
        "Опишите торговую стратегию на обычном языке.\n\n"
        "<b>Примеры:</b>\n"
        "• <i>/strategy BTC лонг 5x RSI ниже 20, стоп 3%</i>\n"
        "• <i>/strategy ETH шорт EMA 21 x EMA 55 на 4h, тейк 5%</i>\n"
        "• <i>SOL лонг при цене выше SMA 200 и RSI &lt; 40</i>\n\n"
        f"📝 Бесплатных промптов: <b>{free}</b>"
    )

    if free == 0:
        text += "\n💎 Следующий промпт: <b>50 Stars (~$1)</b>"

    await message.answer(text, parse_mode="HTML")
    await state.set_state(StrategyStates.waiting_for_prompt)


@router.message(Command("optimize"))
async def cmd_optimize(message: Message, state: FSMContext, session: AsyncSession):
    """
    Прогнать все готовые стратегии по выбранному активу и запустить подходящую с этим активом.
    Без аргументов — подсказка. С аргументом (актив) — бэктест по этому активу, выбор и запуск.
    """
    await state.clear()
    result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = result.scalar_one_or_none()

    if not user:
        await message.answer("❌ Сначала нажмите /start для создания аккаунта.")
        return

    raw_text = message.text or ""
    inline_args = raw_text.split(maxsplit=1)[1].strip() if len(raw_text.split(maxsplit=1)) > 1 else ""

    if not inline_args:
        await message.answer(
            "📊 <b>/optimize</b> — подбор готовой стратегии под <b>конкретный актив</b>.\n\n"
            "Прогоняю все пресеты по историческим данным по выбранному активу. "
            "Вы выбираете подходящую и запускаете её <b>именно с этим активом</b> (не с BTC).\n\n"
            "💎 Стоимость: 3 промпта.\n\n"
            "<b>Примеры:</b>\n"
            "• <code>/optimize ETH</code> — по ETH (90 дней, 1h)\n"
            "• <code>/optimize TON 90 дней 1h</code>\n"
            "• <code>/optimize HYPE 30 дней 4h</code>\n\n"
            "Укажите актив (и при желании период/таймфрейм).",
            parse_mode="HTML",
        )
        return

    asset, timeframe, days = _parse_optimize_request(inline_args)
    status_msg = await message.answer(
        f"⏳ Прогоняю все стратегии по <b>{asset}</b>, {timeframe}, 30 и 90 дней…",
        parse_mode="HTML",
    )

    try:
        rows = await asyncio.to_thread(
            run_preset_optimize,
            coin=asset,
            timeframe=timeframe,
            top_n=5,
        )
        body = format_optimize_top_message(
            rows,
            coin=asset,
            timeframe=timeframe,
        )
        body += f"\n\n✅ Все стратегии — для актива <b>{asset}</b>. Кнопка «Запустить» запустит с этим активом."
        add_buttons = []
        for i, r in enumerate(rows, 1):
            add_buttons.append([
                InlineKeyboardButton(
                    text=f"➕ Добавить №{i}",
                    callback_data=f"preset_add:{r.preset_id}:{asset}:{timeframe}",
                ),
                InlineKeyboardButton(
                    text=f"🚀 Запустить №{i}",
                    callback_data=f"preset_add_go:{r.preset_id}:{asset}:{timeframe}",
                ),
            ])
        add_buttons.append([InlineKeyboardButton(text="📋 Мои стратегии", callback_data="open_mystrategy")])
        kb = InlineKeyboardMarkup(inline_keyboard=add_buttons)
        await status_msg.edit_text(body, parse_mode="HTML", reply_markup=kb)
    except Exception as e:
        logger.exception("Preset optimize failed")
        await status_msg.edit_text(
            f"❌ Ошибка при бэктесте: {html_mod.escape(str(e)[:200])}",
            parse_mode="HTML",
        )


@router.message(StrategyStates.waiting_for_prompt)
async def process_strategy_prompt(message: Message, state: FSMContext, session: AsyncSession):
    """Process the strategy prompt text (FSM handler)."""
    user_text = message.text.strip() if message.text else ""
    if not user_text:
        await message.answer("❌ Отправьте текстовое описание.")
        return
    await _process_strategy_text(message, state, session, user_text)


async def _process_strategy_text(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    user_text: str,
):
    """Core strategy parsing logic — called from both /strategy inline and FSM."""
    data = await state.get_data()
    is_editing = data.get("editing", False)
    prev_prompt = data.get("prev_prompt", "")

    # If editing — combine previous prompt with correction
    if is_editing and prev_prompt:
        prompt = f"{prev_prompt}. Изменения: {user_text}"
        await state.update_data(editing=False)
    else:
        prompt = user_text

    if len(prompt) < 10:
        await message.answer("❌ Описание слишком короткое. Минимум 10 символов.")
        return

    # Get user
    result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user:
        await message.answer("❌ Ошибка. Нажмите /start")
        await state.clear()
        return

    # Check free prompts
    if user.free_prompts_remaining <= 0:
        await state.update_data(prompt=prompt, user_id=user.id)
        await state.set_state(StrategyStates.waiting_for_payment)
        await send_prompt_invoice(message)
        return

    # Free prompt — parse immediately
    await _do_parse(message, state, session, user, prompt, is_free=True)


@router.message(StrategyStates.waiting_for_payment, F.successful_payment)
async def on_paid_prompt(message: Message, state: FSMContext, session: AsyncSession):
    """After successful payment, proceed with parsing."""
    data = await state.get_data()
    prompt = data.get("prompt", "")
    user_id = data.get("user_id")

    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user or not prompt:
        await message.answer("❌ Ошибка. Попробуйте /strategy заново.")
        await state.clear()
        return

    payment_id = message.successful_payment.telegram_payment_charge_id
    await state.update_data(payment_id=payment_id)

    await _do_parse(message, state, session, user, prompt, is_free=False, payment_id=payment_id)


async def _do_parse(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    user: User,
    prompt: str,
    is_free: bool,
    payment_id: str | None = None,
):
    """Common parsing logic for free and paid prompts."""
    await message.answer("⏳ Анализирую стратегию...")

    try:
        result = await asyncio.to_thread(parse_strategy, prompt)
    except RuntimeError as e:
        await message.answer(f"❌ {str(e)}")
        await state.clear()
        return

    if not result.success:
        # LLM needs more info — don't charge
        if result.questions:
            text = "🤔 <b>Нужно уточнить:</b>\n\n"
            for q in result.questions:
                if q:  # skip empty strings
                    text += f"• {html_mod.escape(str(q))}\n"
            text += "\nВыберите подсказку или отправьте своё описание:"
            await message.answer(
                text,
                parse_mode="HTML",
                reply_markup=_hint_keyboard(prompt),
            )
            # Keep previous prompt for editing and stay in waiting state
            await state.update_data(editing=True, prev_prompt=prompt)
            await state.set_state(StrategyStates.waiting_for_prompt)
        else:
            await message.answer(f"❌ {result.error or 'Ошибка парсинга'}")
            await state.clear()
        return

    # Success — charge the prompt
    if is_free:
        user.free_prompts_remaining = max(0, user.free_prompts_remaining - 1)

    # Record prompt usage
    usage = PromptUsage(
        user_id=user.id,
        is_free=is_free,
        telegram_payment_id=payment_id,
        stars_amount=0 if is_free else 50,
        prompt_text=prompt,
    )
    session.add(usage)

    # Store parsed strategy in FSM for confirmation
    strategy_dict = result.strategy.model_dump()
    await state.update_data(
        parsed_strategy=strategy_dict,
        prompt=prompt,
        usage_id=None,  # Will be set after commit
    )

    await session.commit()

    # Show parsed result
    display = format_strategy_for_display(result.strategy)
    remaining = user.free_prompts_remaining
    footer = f"\n\n📝 Бесплатных промптов осталось: <b>{remaining}</b>"

    await message.answer(
        display + footer + "\n\n<b>Подтвердить стратегию?</b>",
        parse_mode="HTML",
        reply_markup=confirm_strategy_keyboard(),
    )
    await state.set_state(StrategyStates.waiting_for_confirmation)


# ── Confirmation callbacks ───────────────────────────────────────


def _mystrategy_button() -> InlineKeyboardMarkup:
    """Кнопка «Мои стратегии» для ответов."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📋 Мои стратегии", callback_data="open_mystrategy")],
    ])


async def _save_strategy_from_fsm(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    *,
    status: str = "draft",
) -> Strategy | None:
    """Сохранить стратегию из FSM в БД. Возвращает Strategy или None."""
    data = await state.get_data()
    strategy_dict = data.get("parsed_strategy")
    if not strategy_dict:
        return None

    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user:
        return None

    rules = {}
    for key in ["entry_long", "exit_long", "entry_short", "exit_short"]:
        rule_data = strategy_dict.get(key)
        if rule_data:
            rules[key] = rule_data
    risk_data = strategy_dict.get("risk", {})
    prompt = data.get("prompt", "")

    strategy = Strategy(
        user_id=user.id,
        name=strategy_dict["name"],
        description=strategy_dict.get("description", ""),
        asset=strategy_dict["asset"],
        timeframe=strategy_dict["timeframe"],
        leverage=strategy_dict.get("leverage", 1),
        position_size_pct=strategy_dict.get("position_size_pct", 10),
        rules=rules,
        risk=risk_data,
        status=status,
        original_prompt=prompt,
    )
    session.add(strategy)
    await session.commit()
    return strategy


@router.callback_query(F.data == "confirm_strategy")
async def cb_confirm_strategy(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Сохранить стратегию как черновик."""
    strategy = await _save_strategy_from_fsm(callback, state, session, status="draft")
    if not strategy:
        await callback.answer("❌ Стратегия не найдена", show_alert=True)
        await state.clear()
        return

    logger.info("Strategy saved as draft", strategy_id=strategy.id, user_id=strategy.user_id)
    await callback.message.edit_text(
        f"✅ <b>Стратегия сохранена!</b>\n\n"
        f"📊 {strategy.name}\n"
        f"💎 {strategy.asset} | {strategy.timeframe} | {strategy.leverage}x\n"
        f"📋 Статус: <b>Черновик</b>\n\n"
        "Запустить или изменить — в разделе «Мои стратегии».",
        parse_mode="HTML",
        reply_markup=_mystrategy_button(),
    )
    await state.clear()
    await callback.answer()


@router.callback_query(F.data == "confirm_strategy_activate")
async def cb_confirm_strategy_activate(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Сохранить стратегию и сразу запустить."""
    strategy = await _save_strategy_from_fsm(callback, state, session, status="active")
    if not strategy:
        await callback.answer("❌ Стратегия не найдена", show_alert=True)
        await state.clear()
        return

    logger.info("Strategy saved and activated", strategy_id=strategy.id, user_id=strategy.user_id)
    await callback.message.edit_text(
        f"✅ <b>Стратегия сохранена и запущена!</b>\n\n"
        f"📊 {strategy.name}\n"
        f"💎 {strategy.asset} | {strategy.timeframe} | {strategy.leverage}x\n"
        f"📋 Статус: <b>🟢 active</b>\n\n"
        "Управление: пауза, стоп — в разделе «Мои стратегии».",
        parse_mode="HTML",
        reply_markup=_mystrategy_button(),
    )
    await state.clear()
    await callback.answer()


@router.callback_query(F.data == "edit_strategy")
async def cb_edit_strategy(callback: CallbackQuery, state: FSMContext):
    """Let user send corrections to the strategy."""
    data = await state.get_data()
    prev_prompt = data.get("prompt", "")

    # Mark that we're editing — keep the previous prompt
    await state.update_data(editing=True, prev_prompt=prev_prompt)
    await state.set_state(StrategyStates.waiting_for_prompt)

    await callback.message.edit_text(
        "✏️ <b>Редактирование стратегии</b>\n\n"
        "Напишите что изменить, например:\n"
        "• <i>плечо 3x</i>\n"
        "• <i>стоп-лосс 5%</i>\n"
        "• <i>таймфрейм 4h</i>\n\n"
        "Или отправьте полное новое описание.",
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("backtest:"))
async def cb_backtest(callback: CallbackQuery, state: FSMContext):
    """Run a backtest on the parsed strategy."""
    days_str = callback.data.removeprefix("backtest:")
    days = int(days_str) if days_str.isdigit() else 90

    data = await state.get_data()
    strategy_dict = data.get("parsed_strategy")

    if not strategy_dict:
        await callback.answer("❌ Стратегия не найдена", show_alert=True)
        return

    await callback.message.edit_text(
        f"📊 <b>Запускаю бэктест за {days} дней...</b>\n\n"
        f"⏳ Загружаю исторические свечи и считаю индикаторы...",
        parse_mode="HTML",
    )
    await callback.answer()

    try:
        result = await asyncio.to_thread(run_backtest, strategy=strategy_dict, days=days)
        text = format_backtest_result(result)
    except Exception as e:
        text = f"❌ Ошибка бэктеста: {html_mod.escape(str(e)[:200])}"

    # Show backtest result with confirmation buttons
    await callback.message.edit_text(
        text + "\n\n<b>Подтвердить стратегию?</b>",
        parse_mode="HTML",
        reply_markup=confirm_strategy_keyboard(),
    )


@router.callback_query(F.data == "cancel_strategy")
async def cb_cancel_strategy(callback: CallbackQuery, state: FSMContext):
    """Cancel strategy creation."""
    await state.clear()
    await callback.message.edit_text("❌ Создание стратегии отменено.")
    await callback.answer()


@router.callback_query(F.data.startswith("hint:"))
async def cb_hint(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Apply a hint — build a clean prompt from scratch using hint + known params."""
    hint_key = callback.data.removeprefix("hint:")
    hint_text = HINT_MAP.get(hint_key, hint_key)
    data = await state.get_data()
    prev_prompt = data.get("prev_prompt", "")

    # Extract useful params from previous prompt (asset, risk, leverage)
    # but do NOT include the original vague conditions
    parts = [hint_text]

    # Try to find asset mention
    asset_found = False
    for asset in ("BTC", "ETH", "SOL", "DOGE", "XRP", "AVAX", "ARB", "MATIC", "LINK"):
        if asset.lower() in prev_prompt.lower():
            parts.insert(0, f"{asset} лонг")
            asset_found = True
            break
    if not asset_found:
        parts.insert(0, "BTC лонг")

    # Extract risk keywords from prev prompt
    import re
    tp = re.search(r'(?:тейк|профит|take.?profit)\D*(\d+)', prev_prompt, re.IGNORECASE)
    sl = re.search(r'(?:стоп|stop.?loss)\D*(\d+)', prev_prompt, re.IGNORECASE)
    if tp:
        parts.append(f"тейк-профит {tp.group(1)}%")
    if sl:
        parts.append(f"стоп-лосс {sl.group(1)}%")

    combined = ", ".join(parts)
    await state.update_data(editing=False, prev_prompt=combined)

    # Get user
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("❌ Нажмите /start", show_alert=True)
        await state.clear()
        return

    await callback.message.edit_text("⏳ Анализирую стратегию...")
    await callback.answer()

    # Re-parse with hint
    await _do_parse(callback.message, state, session, user, combined, is_free=True)


# ── /mystrategy and open_mystrategy (общий контент) ────────────────────────


async def _build_mystrategy_content(session: AsyncSession, user: User) -> tuple[str, InlineKeyboardMarkup]:
    """Построить текст и клавиатуру: запущенные/остановленные стратегии, затем черновики."""
    try:
        return await _build_mystrategy_content_impl(session, user)
    except Exception as e:
        logger.exception("_build_mystrategy_content failed", error=str(e))
        fallback_kb = InlineKeyboardMarkup(inline_keyboard=[])
        return (
            "📋 <b>Мои стратегии</b>\n\n❌ Ошибка загрузки списка. Попробуйте позже или напишите в поддержку.",
            fallback_kb,
        )


async def _build_mystrategy_content_impl(session: AsyncSession, user: User) -> tuple[str, InlineKeyboardMarkup]:
    result = await session.execute(
        select(Strategy).where(Strategy.user_id == user.id)
    )
    all_strategies = result.scalars().all()
    running = [s for s in all_strategies if s.status in ("active", "paused")]
    stopped = [s for s in all_strategies if s.status == "stopped"]
    drafts = [s for s in all_strategies if s.status == "draft"]

    lines = ["📋 <b>Мои стратегии</b>\n"]
    buttons = []

    def _safe_name(s: Strategy) -> str:
        return (s.name or "?").strip() or "?"

    # Блок: Запущенные (active, paused)
    if running:
        lines.append("\n🟢 <b>Запущенные</b>")
        for s in running:
            name = _safe_name(s)
            status_emoji = "🟢" if s.status == "active" else "⏸"
            lines.append(
                f"{status_emoji} <b>{html_mod.escape(name)}</b> — {s.asset or '?'} | {s.timeframe or '?'} | {s.leverage or 1}x"
            )
            buttons.append([
                InlineKeyboardButton(text=f"⏸ Пауза: {name[:20]}", callback_data=f"strat_pause:{s.id}"),
                InlineKeyboardButton(text=f"🗑 Удалить", callback_data=f"strat_delete:{s.id}"),
            ])

    # Блок: Остановленные
    if stopped:
        lines.append("\n🔴 <b>Остановленные</b>")
        for s in stopped:
            name = _safe_name(s)
            lines.append(
                f"🔴 <b>{html_mod.escape(name)}</b> — {s.asset or '?'} | {s.timeframe or '?'} | {s.leverage or 1}x"
            )
            buttons.append([
                InlineKeyboardButton(text=f"🚀 Запустить: {name[:20]}", callback_data=f"strat_start:{s.id}"),
                InlineKeyboardButton(text=f"🗑 Удалить", callback_data=f"strat_delete:{s.id}"),
            ])

    # Если нет ни запущенных, ни остановленных — сообщение
    if not running and not stopped:
        if not drafts:
            lines.append(
                "\nНет запущенных или остановленных стратегий.\n"
                "Добавьте из /optimize или создайте через /strategy."
            )
        else:
            lines.append("\nЗапущенных и остановленных пока нет.")

    # Блок: Черновики (если есть)
    if drafts:
        lines.append("\n📝 <b>Черновики</b>")
        for s in drafts:
            name = _safe_name(s)
            lines.append(
                f"📝 <b>{html_mod.escape(name)}</b> — {s.asset or '?'} | {s.timeframe or '?'} | {s.leverage or 1}x"
            )
            buttons.append([
                InlineKeyboardButton(text=f"🚀 Запустить: {name[:20]}", callback_data=f"strat_start:{s.id}"),
                InlineKeyboardButton(text=f"🗑 Удалить", callback_data=f"strat_delete:{s.id}"),
            ])

    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons)


@router.message(Command("mystrategy"))
async def cmd_my_strategies(message: Message, state: FSMContext, session: AsyncSession):
    """Показать запущенные, остановленные стратегии и черновики."""
    await state.clear()
    result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user:
        await message.answer("❌ Нажмите /start")
        return
    text, keyboard = await _build_mystrategy_content(session, user)
    await message.answer(text, parse_mode="HTML", reply_markup=keyboard)


@router.callback_query(F.data == "open_mystrategy")
async def cb_open_mystrategy(callback: CallbackQuery, session: AsyncSession):
    """Открыть экран «Мои стратегии» по кнопке."""
    await callback.answer()
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user:
        await callback.message.answer("❌ Нажмите /start")
        return
    text, keyboard = await _build_mystrategy_content(session, user)
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=keyboard)


# ── Preset strategies list ───────────────────────────────────────


@router.callback_query(F.data == "preset_list")
async def cb_preset_list(callback: CallbackQuery, session: AsyncSession):
    """Show list of preset strategies to add."""
    await callback.answer()
    user_result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = user_result.scalar_one_or_none()
    if not user:
        await callback.message.answer("❌ Нажмите /start")
        return

    lines = ["📦 <b>Готовые стратегии</b>\n\nВыберите стратегию — она добавится в черновики.\n"]
    buttons = []
    row = []
    for p in PRESET_STRATEGIES:
        name = p.get("name", p.get("id", "?"))[:22]
        row.append(InlineKeyboardButton(text=f"➕ {name}", callback_data=f"preset_add:{p['id']}"))
        if len(row) >= 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)

    await callback.message.edit_text(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )


def _parse_preset_add_callback(data: str) -> tuple[str, str | None, str | None]:
    """Parse preset_add or preset_add_go callback. Returns (preset_id, asset_or_none, timeframe_or_none)."""
    raw = data.split(":", 1)[1]
    parts = raw.split(":")
    preset_id = parts[0]
    asset = parts[1] if len(parts) >= 3 else None
    timeframe = parts[2] if len(parts) >= 3 else None
    return preset_id, asset, timeframe


@router.callback_query(F.data.startswith("preset_add:"))
async def cb_preset_add(callback: CallbackQuery, session: AsyncSession):
    """Add a preset strategy as draft. Из /optimize передаём asset и timeframe для правильного актива."""
    preset_id, opt_asset, opt_timeframe = _parse_preset_add_callback(callback.data)

    user_result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = user_result.scalar_one_or_none()
    if not user:
        await callback.answer("❌ Нажмите /start", show_alert=True)
        return

    preset = get_preset_by_id(preset_id)
    if not preset:
        await callback.answer("❌ Стратегия не найдена", show_alert=True)
        return

    original_prompt = f"Preset:{preset_id}:{opt_asset}" if opt_asset else f"Preset:{preset_id}"
    existing = await session.execute(
        select(Strategy).where(
            Strategy.user_id == user.id,
            Strategy.original_prompt == original_prompt,
        )
    )
    if existing.scalar_one_or_none():
        await callback.answer("✅ Уже в «Мои стратегии»", show_alert=False)
        return

    await callback.answer()

    params = get_strategy_create_params(preset)
    if opt_asset:
        params["asset"] = opt_asset
    if opt_timeframe:
        params["timeframe"] = opt_timeframe
    strategy = Strategy(
        user_id=user.id,
        **params,
        status="draft",
        original_prompt=original_prompt,
    )
    session.add(strategy)
    await session.commit()

    buttons = []
    row = []
    for p in PRESET_STRATEGIES:
        name = p.get("name", p.get("id", "?"))[:22]
        row.append(InlineKeyboardButton(text=f"➕ {name}", callback_data=f"preset_add:{p['id']}"))
        if len(row) >= 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton(text="📋 Мои стратегии", callback_data="open_mystrategy")])
    new_text = (
        callback.message.text + f"\n\n✅ <b>{html_mod.escape(params['name'])}</b> добавлена в черновики."
    )
    await callback.message.edit_text(
        new_text,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )


@router.callback_query(F.data.startswith("preset_add_go:"))
async def cb_preset_add_go(callback: CallbackQuery, session: AsyncSession):
    """Добавить пресет с активом/таймфреймом из /optimize и сразу запустить стратегию."""
    preset_id, opt_asset, opt_timeframe = _parse_preset_add_callback(callback.data)
    if not opt_asset or not opt_timeframe:
        await callback.answer("❌ Используйте кнопку из результата /optimize", show_alert=True)
        return

    user_result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = user_result.scalar_one_or_none()
    if not user:
        await callback.answer("❌ Нажмите /start", show_alert=True)
        return

    preset = get_preset_by_id(preset_id)
    if not preset:
        await callback.answer("❌ Стратегия не найдена", show_alert=True)
        return

    original_prompt = f"Preset:{preset_id}:{opt_asset}"
    existing = await session.execute(
        select(Strategy).where(
            Strategy.user_id == user.id,
            Strategy.original_prompt == original_prompt,
        )
    )
    if existing.scalar_one_or_none():
        await callback.answer("✅ Эта стратегия уже добавлена. Запустите в «Мои стратегии»", show_alert=True)
        return

    await callback.answer()

    params = get_strategy_create_params(preset)
    params["asset"] = opt_asset
    params["timeframe"] = opt_timeframe
    strategy = Strategy(
        user_id=user.id,
        **params,
        status="draft",
        original_prompt=original_prompt,
    )
    session.add(strategy)
    await session.flush()

    try:
        await create_free_subscription_for_strategy(session, user, strategy)
    except Exception as e:
        logger.exception(
            "Create free subscription failed on preset_add_go",
            strategy_id=strategy.id,
            error=str(e),
        )
        await callback.message.answer("❌ Ошибка подписки. Проверьте логи и миграции БД (DEPLOY.md).")
        return

    strategy.status = "active"
    await session.commit()

    from app.core.engine_worker import reset_strategy_timer
    reset_strategy_timer(strategy.id)

    wallet_result = await session.execute(select(Wallet).where(Wallet.user_id == user.id))
    wallet = wallet_result.scalar_one_or_none()
    balance_warning = await _check_balance_warning(wallet, strategy.position_size_pct)

    await callback.message.edit_text(
        callback.message.text
        + f"\n\n🚀 <b>{html_mod.escape(strategy.name)}</b> ({strategy.asset}, {strategy.timeframe}) — запущена.\n"
        + balance_warning,
        parse_mode="HTML",
    )


# ── Balance check helper ─────────────────────────────────────────


async def _check_balance_warning(
    wallet: "Wallet | None",
    position_size_pct: float | None = None,
) -> str:
    """
    Check wallet balance and return a warning string for Telegram (HTML).
    Address is always shown in monospace (<code>).
    """
    if not wallet:
        return "\n\n⚠️ <b>Кошелёк не найден!</b> Создайте: /wallet"

    addr = wallet.address
    addr_mono = f"<code>{addr}</code>"

    try:
        balance_info = await asyncio.to_thread(hl.get_balance, addr)
        free = balance_info.get("free_balance", 0.0)
        psp = position_size_pct or 10.0
        min_balance = 10.0 / (psp / 100)

        if free < 1.0:
            return (
                f"\n\n⚠️ <b>Баланс: ${free:.2f}</b> — недостаточно для торговли.\n"
                f"Отправьте USDC (Arbitrum) на адрес:\n{addr_mono}"
            )
        elif free < min_balance:
            return (
                f"\n\n⚠️ <b>Баланс: ${free:.2f}</b> — при {psp}% позиции "
                f"ордер составит ${free * psp / 100:.2f} (мин. $10).\n"
                f"Рекомендуется: ${min_balance:.0f}+\n"
                f"Адрес для пополнения:\n{addr_mono}"
            )
        else:
            return f"\n\n💰 Баланс: ${free:.2f} — ОК"
    except Exception:
        return (
            f"\n\n⚠️ Не удалось проверить баланс.\n"
            f"Адрес кошелька:\n{addr_mono}"
        )


# ── Strategy control callbacks ───────────────────────────────────


@router.callback_query(F.data.startswith("sub_30d:"))
async def cb_sub_30d(callback: CallbackQuery, session: AsyncSession):
    """Подписка на стратегию на 30 дней (бесплатно)."""
    strategy_id = int(callback.data.removeprefix("sub_30d:"))

    result = await session.execute(
        select(Strategy).where(Strategy.id == strategy_id)
    )
    strategy = result.scalar_one_or_none()
    if not strategy:
        await callback.answer("❌ Стратегия не найдена", show_alert=True)
        return

    user_result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = user_result.scalar_one_or_none()
    if not user or strategy.user_id != user.id:
        await callback.answer("❌ Нет доступа", show_alert=True)
        return

    # Уже есть активная подписка на эту стратегию?
    existing = await session.execute(
        select(Subscription).where(
            Subscription.subscriber_id == user.id,
            Subscription.source_strategy_id == strategy_id,
            Subscription.status == "active",
        )
    )
    if existing.scalar_one_or_none():
        await callback.answer("✅ Вы уже подписаны на эту стратегию", show_alert=True)
        return

    try:
        sub = await create_free_subscription_for_strategy(session, user, strategy)
        expires_str = sub.expires_at.strftime("%d.%m.%Y") if sub.expires_at else "—"
        await callback.answer("✅ Подписка оформлена!")
        await callback.message.edit_text(
            callback.message.text
            + f"\n\n🔔 <b>{html_mod.escape(strategy.name)}</b> — подписка на 30 дней (бесплатно).\n"
            f"Действует до: {expires_str}\n"
            f"Стратегия запущена.",
            parse_mode="HTML",
        )
    except Exception as e:
        logger.exception("Create free subscription failed", strategy_id=strategy_id)
        await callback.answer("❌ Ошибка оформления подписки", show_alert=True)


@router.callback_query(F.data.startswith("strat_start:"))
async def cb_strat_start(callback: CallbackQuery, session: AsyncSession):
    """Start/resume a strategy."""
    strategy_id = int(callback.data.removeprefix("strat_start:"))

    result = await session.execute(
        select(Strategy).where(Strategy.id == strategy_id)
    )
    strategy = result.scalar_one_or_none()

    if not strategy:
        await callback.answer("❌ Стратегия не найдена", show_alert=True)
        return

    user_result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = user_result.scalar_one_or_none()
    if not user or strategy.user_id != user.id:
        await callback.answer("❌ Нет доступа", show_alert=True)
        return

    await callback.answer()

    # Если подписки ещё нет — оформить 30д бесплатно, затем запуск
    existing_sub = await session.execute(
        select(Subscription).where(
            Subscription.subscriber_id == user.id,
            Subscription.source_strategy_id == strategy_id,
            Subscription.status == "active",
        )
    )
    if not existing_sub.scalar_one_or_none():
        try:
            await create_free_subscription_for_strategy(session, user, strategy)
        except Exception:
            logger.exception("Create free subscription failed on strat_start", strategy_id=strategy_id)
            await callback.message.answer("❌ Ошибка оформления подписки")
            return
        sub_note = "\nПодписка 30 дней (бесплатно) оформлена."
    else:
        strategy.status = "active"
        await session.commit()
        sub_note = ""

    # Reset timer so engine picks it up immediately
    from app.core.engine_worker import reset_strategy_timer
    reset_strategy_timer(strategy_id)

    wallet_result = await session.execute(
        select(Wallet).where(Wallet.user_id == user.id)
    )
    wallet = wallet_result.scalar_one_or_none()
    balance_warning = await _check_balance_warning(wallet, strategy.position_size_pct)

    await callback.message.edit_text(
        callback.message.text
        + f"\n\n🚀 <b>{html_mod.escape(strategy.name)}</b> — статус: 🟢 active\n"
        f"Торговый движок начнёт отслеживать сигналы.{sub_note}"
        + balance_warning,
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("strat_pause:"))
async def cb_strat_pause(callback: CallbackQuery, session: AsyncSession):
    """Pause a strategy (keeps positions open, stops new entries)."""
    strategy_id = int(callback.data.removeprefix("strat_pause:"))

    result = await session.execute(
        select(Strategy).where(Strategy.id == strategy_id)
    )
    strategy = result.scalar_one_or_none()
    if not strategy:
        await callback.answer("❌ Не найдена", show_alert=True)
        return

    user_result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = user_result.scalar_one_or_none()
    if not user or strategy.user_id != user.id:
        await callback.answer("❌ Нет доступа", show_alert=True)
        return

    await callback.answer()

    strategy.status = "paused"
    await session.commit()
    await callback.message.edit_text(
        callback.message.text
        + f"\n\n⏸ <b>{html_mod.escape(strategy.name)}</b> — поставлена на паузу.\n"
        f"Открытые позиции остаются. Новые сигналы игнорируются.\n"
        f"Возобновить — кнопка ниже.",
        parse_mode="HTML",
        reply_markup=_mystrategy_button(),
    )


@router.callback_query(F.data.startswith("strat_delete:"))
async def cb_strat_delete(callback: CallbackQuery, session: AsyncSession):
    """Удалить стратегию (для всех статусов: запущена, на паузе, остановлена, черновик)."""
    strategy_id = int(callback.data.removeprefix("strat_delete:"))

    result = await session.execute(
        select(Strategy).where(Strategy.id == strategy_id)
    )
    strategy = result.scalar_one_or_none()
    if not strategy:
        await callback.answer("❌ Стратегия не найдена", show_alert=True)
        return

    user_result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = user_result.scalar_one_or_none()
    if not user or strategy.user_id != user.id:
        await callback.answer("❌ Нет доступа", show_alert=True)
        return

    await callback.answer()
    name = (strategy.name or "?").strip() or "?"
    await session.delete(strategy)
    await session.commit()

    text, keyboard = await _build_mystrategy_content(session, user)
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=keyboard)
    await callback.message.answer(f"🗑 Стратегия <b>{html_mod.escape(name)}</b> удалена.", parse_mode="HTML")


# ══════════════════════════════════════════════════════════════════
# STRATEGY OPTIMIZER — /optimize command
# ══════════════════════════════════════════════════════════════════


def _optimize_keyboard() -> InlineKeyboardMarkup:
    """Keyboard shown after optimization completes."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🚀 Запустить стратегию", callback_data="opt_activate"),
        ],
        [
            InlineKeyboardButton(text="💾 Сохранить", callback_data="opt_save"),
            InlineKeyboardButton(text="🔄 Ещё раз", callback_data="opt_retry"),
        ],
        [
            InlineKeyboardButton(text="❌ Отмена", callback_data="opt_cancel"),
        ],
    ])


@router.message(OptimizerStates.waiting_for_description)
async def process_optimize_prompt(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
):
    """Process optimizer request from user (FSM handler)."""
    user_text = message.text.strip() if message.text else ""

    if not user_text:
        await message.answer("❌ Отправьте текстовое описание.")
        return

    # Get user
    result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user:
        await message.answer("❌ Нажмите /start")
        return

    await _run_optimize(message, state, session, user, user_text)


async def _run_optimize(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    user: User,
    user_text: str,
):
    """Core optimization logic — called from both /optimize inline and FSM."""
    # Check free prompts (optimize costs OPTIMIZE_PROMPT_COST prompts)
    if user.free_prompts_remaining < OPTIMIZE_PROMPT_COST:
        short = OPTIMIZE_PROMPT_COST - user.free_prompts_remaining
        await message.answer(
            f"⚡ Оптимизация стоит <b>{OPTIMIZE_PROMPT_COST} промпта</b>, "
            f"а у вас осталось <b>{user.free_prompts_remaining}</b>.\n\n"
            f"💎 Не хватает: <b>{short}</b>. Оплатите дополнительные промпты.",
            parse_mode="HTML",
        )
        await send_prompt_invoice(message)
        return

    # Parse asset and params from user text
    asset, timeframe, days = _parse_optimize_request(user_text)

    progress_msg = await message.answer(
        f"🏆 <b>Запускаю AI-оптимизацию...</b>\n\n"
        f"💎 Актив: <b>{asset}</b>\n"
        f"⏱ Таймфрейм: <b>{timeframe}</b>\n"
        f"📅 Период: <b>{days} дней</b>\n\n"
        f"🔬 Генерирую 6 стратегий...\n"
        f"⏳ Это займёт ~30-60 секунд...",
        parse_mode="HTML",
    )

    try:
        opt_result = await asyncio.to_thread(
            run_optimization,
            asset=asset,
            timeframe=timeframe,
            days=days,
            user_request=user_text,
        )

        display_text = format_optimization_result(opt_result)

        # Charge prompts (optimize costs OPTIMIZE_PROMPT_COST)
        user.free_prompts_remaining = max(0, user.free_prompts_remaining - OPTIMIZE_PROMPT_COST)
        session.add(PromptUsage(
            user_id=user.id,
            prompt_text=f"[optimize x{OPTIMIZE_PROMPT_COST}] {user_text}",
            is_free=True,
        ))
        await session.commit()

        # Save best strategy in FSM for potential saving
        if opt_result.best and opt_result.best.parsed:
            await state.set_state(OptimizerStates.waiting_for_confirmation)
            await state.update_data(
                optimized_strategy=opt_result.best.strategy,
                original_prompt=user_text,
            )

            display_text += (
                f"\n\n📝 Бесплатных промптов осталось: "
                f"<b>{user.free_prompts_remaining}</b>"
            )

            await progress_msg.edit_text(
                display_text,
                parse_mode="HTML",
                reply_markup=_optimize_keyboard(),
            )
        else:
            await state.clear()
            display_text += (
                f"\n\n📝 Бесплатных промптов осталось: "
                f"<b>{user.free_prompts_remaining}</b>"
            )
            await progress_msg.edit_text(display_text, parse_mode="HTML")

    except Exception as e:
        logger.error("Optimization failed", error=str(e), exc_info=True)
        await progress_msg.edit_text(
            f"❌ Ошибка оптимизации: {html_mod.escape(str(e)[:200])}",
            parse_mode="HTML",
        )
        await state.clear()


@router.callback_query(F.data == "opt_activate")
async def cb_opt_activate(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Save and activate the best optimized strategy."""
    data = await state.get_data()
    strategy_dict = data.get("optimized_strategy")

    if not strategy_dict:
        await callback.answer("❌ Стратегия не найдена", show_alert=True)
        return

    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("❌ Нажмите /start", show_alert=True)
        return

    strategy = Strategy(
        user_id=user.id,
        name=strategy_dict.get("name", "Optimized Strategy"),
        asset=strategy_dict.get("asset", "BTC"),
        timeframe=strategy_dict.get("timeframe", "1h"),
        leverage=strategy_dict.get("leverage", 1),
        position_size_pct=strategy_dict.get("position_size_pct", 10.0),
        rules={
            "entry_long": strategy_dict.get("entry_long"),
            "exit_long": strategy_dict.get("exit_long"),
            "entry_short": strategy_dict.get("entry_short"),
            "exit_short": strategy_dict.get("exit_short"),
        },
        risk=strategy_dict.get("risk", {}),
        original_prompt=data.get("original_prompt", ""),
        status="active",
    )
    session.add(strategy)
    await session.commit()

    # Check balance and warn if needed
    wallet_result = await session.execute(
        select(Wallet).where(Wallet.user_id == user.id)
    )
    wallet = wallet_result.scalar_one_or_none()

    balance_warning = await _check_balance_warning(wallet, strategy.position_size_pct)

    await state.clear()
    await callback.message.edit_text(
        callback.message.text
        + "\n\n🚀 <b>Стратегия активирована!</b>\n"
        f"📊 {strategy.name} | {strategy.asset} | {strategy.timeframe}\n"
        f"Статус: 🟢 active"
        + balance_warning
        + "\n\nУправление — кнопка ниже.",
        parse_mode="HTML",
        reply_markup=_mystrategy_button(),
    )
    await callback.answer("Стратегия активирована!")


@router.callback_query(F.data == "opt_save")
async def cb_opt_save(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Save the best optimized strategy to DB."""
    data = await state.get_data()
    strategy_dict = data.get("optimized_strategy")

    if not strategy_dict:
        await callback.answer("❌ Стратегия не найдена", show_alert=True)
        return

    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("❌ Нажмите /start", show_alert=True)
        return

    strategy = Strategy(
        user_id=user.id,
        name=strategy_dict.get("name", "Optimized Strategy"),
        asset=strategy_dict.get("asset", "BTC"),
        timeframe=strategy_dict.get("timeframe", "1h"),
        leverage=strategy_dict.get("leverage", 1),
        position_size_pct=strategy_dict.get("position_size_pct", 10.0),
        rules={
            "entry_long": strategy_dict.get("entry_long"),
            "exit_long": strategy_dict.get("exit_long"),
            "entry_short": strategy_dict.get("entry_short"),
            "exit_short": strategy_dict.get("exit_short"),
        },
        risk=strategy_dict.get("risk", {}),
        original_prompt=data.get("original_prompt", ""),
        status="draft",
    )
    session.add(strategy)
    await session.commit()

    await state.clear()
    await callback.message.edit_text(
        callback.message.text + "\n\n✅ <b>Лучшая стратегия сохранена!</b>\n"
        "Посмотреть — кнопка ниже.",
        parse_mode="HTML",
        reply_markup=_mystrategy_button(),
    )
    await callback.answer("Сохранено!")


@router.callback_query(F.data == "opt_retry")
async def cb_opt_retry(callback: CallbackQuery, state: FSMContext):
    """Re-run optimization."""
    await state.set_state(OptimizerStates.waiting_for_description)
    await callback.message.edit_text(
        "🔄 <b>Повторная оптимизация</b>\n\n"
        "Опишите что хотите (актив, предпочтения) или просто отправьте тикер:",
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "opt_cancel")
async def cb_opt_cancel(callback: CallbackQuery, state: FSMContext):
    """Cancel optimization."""
    await state.clear()
    await callback.message.edit_text("❌ Оптимизация отменена.")
    await callback.answer()
