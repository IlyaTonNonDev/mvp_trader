"""
Profile handlers — user profile, P&L stats, trade history.

Commands:
- /profile — show user profile with P&L summary
- /trades — show recent trade history
- callback "profile_detailed" — per-strategy breakdown
- callback "trade_history" — paginated trade list
"""

from __future__ import annotations

import structlog
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.core.pnl_service import get_user_pnl_summary, get_user_trades
from app.bot.keyboards import profile_keyboard, back_to_menu_keyboard

logger = structlog.get_logger()
router = Router()


async def _get_user(session: AsyncSession, telegram_id: int) -> User | None:
    """Get user by telegram ID."""
    result = await session.execute(
        select(User).where(User.telegram_id == telegram_id)
    )
    return result.scalar_one_or_none()


def _format_profile(summary) -> str:
    """Format P&L summary into HTML text."""
    # P&L emoji
    total_emoji = "📈" if summary.total_pnl_usd >= 0 else "📉"
    realized_emoji = "📈" if summary.total_realized_pnl_usd >= 0 else "📉"
    unrealized_emoji = "📈" if summary.total_unrealized_pnl_usd >= 0 else "📉"

    lines = [
        f"👤 <b>{summary.display_name}</b>\n",
    ]

    if summary.member_since:
        days = (
            __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            ) - summary.member_since.replace(
                tzinfo=__import__("datetime").timezone.utc
            )
        ).days
        lines.append(f"📅 На платформе: {days} дн.\n")

    lines.append("━━━━━━━━━━━━━━━━━━\n")

    # Account
    lines.append(f"💰 <b>Аккаунт: ${summary.account_value:,.2f}</b>")
    lines.append(f"✅ Свободно: ${summary.free_balance:,.2f}\n")

    # P&L summary
    lines.append(f"{total_emoji} <b>Общий P&L: ${summary.total_pnl_usd:+,.2f}</b>")
    lines.append(
        f"  {realized_emoji} Реализованный: ${summary.total_realized_pnl_usd:+,.2f}"
    )
    lines.append(
        f"  {unrealized_emoji} Нереализованный: ${summary.total_unrealized_pnl_usd:+,.2f}\n"
    )

    # Trade stats
    lines.append("━━━━━━━━━━━━━━━━━━\n")
    lines.append(f"📊 <b>Сделки:</b> {summary.total_trades}")

    if summary.total_trades > 0:
        lines.append(
            f"  ✅ Прибыльных: {summary.winning_trades} | "
            f"❌ Убыточных: {summary.losing_trades}"
        )
        lines.append(f"  🎯 Винрейт: <b>{summary.win_rate:.1f}%</b>")
        lines.append(f"  📈 Средняя сделка: {summary.avg_trade_pnl_pct:+.2f}%")
        lines.append(f"  🏆 Лучшая: {summary.best_trade_pnl_pct:+.2f}%")
        lines.append(f"  💀 Худшая: {summary.worst_trade_pnl_pct:+.2f}%")

    lines.append(f"\n📂 Открытых позиций: {summary.open_positions_count}")

    # Strategies
    lines.append(f"\n🤖 <b>Стратегии:</b> {summary.active_strategies} активных / {summary.total_strategies} всего")

    return "\n".join(lines)


def _format_strategy_stats(summary) -> str:
    """Format per-strategy breakdown."""
    if not summary.strategy_stats:
        return "📊 <b>Стратегии</b>\n\nНет стратегий."

    lines = ["📊 <b>Статистика по стратегиям</b>\n"]

    for s in summary.strategy_stats:
        status_emoji = {
            "active": "🟢",
            "paused": "⏸",
            "stopped": "🔴",
            "draft": "📝",
        }.get(s.status, "⚪")

        pnl_emoji = "📈" if s.realized_pnl_usd >= 0 else "📉"

        lines.append(
            f"\n{status_emoji} <b>{s.strategy_name}</b>\n"
            f"  💎 {s.asset} | {s.timeframe} | {s.leverage}x\n"
            f"  {pnl_emoji} P&L: ${s.realized_pnl_usd:+,.2f} ({s.realized_pnl_pct:+.2f}%)\n"
            f"  📊 Сделок: {s.total_trades}"
        )
        if s.total_trades > 0:
            lines.append(
                f"  (✅ {s.winning_trades} / ❌ {s.losing_trades})"
            )
            lines.append(f"  🎯 WR: {s.win_rate:.0f}% | Ø: {s.avg_pnl_pct:+.2f}%")

    return "\n".join(lines)


def _format_trades(trades, total: int, offset: int) -> str:
    """Format trade history list."""
    if not trades:
        return "📜 <b>История сделок</b>\n\nНет сделок."

    lines = [f"📜 <b>История сделок</b> ({offset + 1}–{offset + len(trades)} из {total})\n"]

    for t in trades:
        if t.action == "open":
            emoji = "🟢" if t.side == "long" else "🔴"
            lines.append(
                f"\n{emoji} <b>OPEN {t.side.upper()}</b> {t.asset}\n"
                f"  📏 Размер: {t.size:.4f} | Цена: ${t.entry_price:,.2f}\n"
                f"  📊 Плечо: {t.leverage}x"
            )
        else:  # close
            pnl_emoji = "✅" if (t.pnl and t.pnl > 0) else "❌"
            pnl_str = f"${t.pnl:+,.2f}" if t.pnl else "N/A"
            pnl_pct_str = f"{t.pnl_pct:+.2f}%" if t.pnl_pct else ""
            lines.append(
                f"\n{pnl_emoji} <b>CLOSE {t.side.upper()}</b> {t.asset}\n"
                f"  💰 P&L: {pnl_str} ({pnl_pct_str})\n"
                f"  📈 {t.entry_price:,.2f} → {t.exit_price:,.2f}" if t.exit_price else
                f"\n{pnl_emoji} <b>CLOSE {t.side.upper()}</b> {t.asset}\n"
                f"  💰 P&L: {pnl_str} ({pnl_pct_str})"
            )

        # Timestamp
        if t.created_at:
            ts = t.created_at.strftime("%d.%m %H:%M")
            lines.append(f"  🕐 {ts}")

    return "\n".join(lines)


# ── /profile command ──────────────────────────────────────────────


@router.message(Command("profile"))
async def cmd_profile(message: Message, session: AsyncSession):
    """Handle /profile — show user P&L summary."""
    user = await _get_user(session, message.from_user.id)
    if not user:
        await message.answer("❌ Профиль не найден. Нажмите /start")
        return

    await message.answer("⏳ Загружаю статистику...")

    try:
        summary = await get_user_pnl_summary(session, user)
        text = _format_profile(summary)
        await message.answer(text, parse_mode="HTML", reply_markup=profile_keyboard())
    except Exception as e:
        logger.error("Profile fetch error", error=str(e))
        await message.answer(f"❌ Ошибка: {str(e)[:200]}")


# ── /trades command ───────────────────────────────────────────────


@router.message(Command("trades"))
async def cmd_trades(message: Message, session: AsyncSession):
    """Handle /trades — show recent trade history."""
    user = await _get_user(session, message.from_user.id)
    if not user:
        await message.answer("❌ Профиль не найден. Нажмите /start")
        return

    trades, total = await get_user_trades(session, user.id, limit=10, offset=0)
    text = _format_trades(trades, total, 0)
    await message.answer(text, parse_mode="HTML", reply_markup=profile_keyboard())


# ── Callbacks ─────────────────────────────────────────────────────


@router.callback_query(F.data == "profile")
async def cb_profile(callback: CallbackQuery, session: AsyncSession):
    """Callback: show profile."""
    await callback.answer()
    user = await _get_user(session, callback.from_user.id)
    if not user:
        await callback.message.answer("❌ Профиль не найден. Нажмите /start")
        return

    await callback.message.edit_text("⏳ Загружаю профиль...", parse_mode="HTML")

    try:
        summary = await get_user_pnl_summary(session, user)
        text = _format_profile(summary)
        await callback.message.edit_text(
            text, parse_mode="HTML", reply_markup=profile_keyboard()
        )
    except Exception as e:
        logger.error("Profile callback error", error=str(e))
        await callback.message.edit_text("❌ Ошибка загрузки профиля")


@router.callback_query(F.data == "profile_detailed")
async def cb_profile_detailed(callback: CallbackQuery, session: AsyncSession):
    """Callback: show per-strategy P&L breakdown."""
    user = await _get_user(session, callback.from_user.id)
    if not user:
        await callback.answer("❌ Профиль не найден", show_alert=True)
        return

    try:
        summary = await get_user_pnl_summary(session, user)
        text = _format_strategy_stats(summary)
        await callback.message.edit_text(
            text, parse_mode="HTML",
            reply_markup=profile_keyboard(include_detailed_stats=False),
        )
    except Exception as e:
        logger.error("Detailed stats error", error=str(e))
        await callback.answer("❌ Ошибка", show_alert=True)
    await callback.answer()


@router.callback_query(F.data == "trade_history")
async def cb_trade_history(callback: CallbackQuery, session: AsyncSession):
    """Callback: show recent trades."""
    user = await _get_user(session, callback.from_user.id)
    if not user:
        await callback.answer("❌ Профиль не найден", show_alert=True)
        return

    trades, total = await get_user_trades(session, user.id, limit=10, offset=0)
    text = _format_trades(trades, total, 0)

    await callback.message.edit_text(
        text, parse_mode="HTML", reply_markup=profile_keyboard()
    )
    await callback.answer()
