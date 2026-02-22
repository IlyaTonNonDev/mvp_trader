"""
/start and /help handlers — onboarding flow.

On /start:
1. Check if user exists in DB
2. If not — create User only (no wallet)
3. If no wallet — show "Подключите API ключ". Wallet создаётся только при подключении API ключа (settings).
"""

from __future__ import annotations

import structlog
from aiogram import Router, F
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy import select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.wallet import Wallet
from app.core.wallet_manager import decrypt_private_key
from app.config import settings
from app.bot.keyboards import (
    wallet_keyboard,
    confirm_export_keyboard,
    back_to_menu_keyboard,
)

logger = structlog.get_logger()
router = Router()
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

ADMIN_TELEGRAM_ID = 367102417

# Подсказка по пополнению (сеть и токен) для mainnet/testnet
def _deposit_network_hint() -> str:
    if settings.USE_TESTNET:
        return "🌐 <b>Сеть:</b> Arbitrum One (Testnet)\n💵 <b>Токен:</b> USDC (testnet), минимум 5 USDC"
    return "🌐 <b>Сеть:</b> Arbitrum One\n💵 <b>Токен:</b> USDC (native), минимум 5 USDC"


def _show_wc_builder(user) -> bool:
    """Show 'Подписать в кошельке' when web link or WC is configured and builder not approved."""
    return bool(
        user.wallet
        and user.wallet.wallet_type == "api_key"
        and not user.wallet.builder_approved
        and settings.HL_BUILDER_ADDRESS
        and (settings.APP_PUBLIC_URL or settings.WALLETCONNECT_PROJECT_ID)
    )


def _withdrawal_hint() -> str:
    app_url = "https://app.hyperliquid-testnet.xyz" if settings.USE_TESTNET else "https://app.hyperliquid.xyz"
    return f"\nДля вывода используйте интерфейс <a href=\"{app_url}\">Hyperliquid</a>."


async def get_or_create_user(session: AsyncSession, message: Message) -> tuple[User, Wallet | None, bool]:
    """
    Get existing user or create new one. Wallet не создаём — только API ключ.

    Returns:
        (user, wallet, has_wallet) — wallet is None пока пользователь не подключит API ключ.
    """
    tg_user = message.from_user

    result = await session.execute(
        select(User).where(User.telegram_id == tg_user.id)
    )
    user = result.scalar_one_or_none()

    if not user:
        user = User(
            telegram_id=tg_user.id,
            username=tg_user.username,
            first_name=tg_user.first_name,
            last_name=tg_user.last_name,
            wallet_type="api_key",
        )
        session.add(user)
        await session.commit()
        await session.refresh(user, ["wallet"])
        logger.info("New user created (no wallet yet)", user_id=user.id, telegram_id=tg_user.id)
        return user, None, False

    await session.refresh(user, ["wallet"])
    return user, user.wallet, user.wallet is not None


def _start_menu_keyboard() -> InlineKeyboardMarkup:
    """Главное меню (профиль первым, затем стратегии, баланс, кошелёк)."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="👤 Профиль", callback_data="profile"),
            InlineKeyboardButton(text="📋 Стратегии", callback_data="open_mystrategy"),
        ],
        [
            InlineKeyboardButton(text="📖 Помощь", callback_data="open_help"),
        ],
        [InlineKeyboardButton(text="💼 Кошелёк", callback_data="main_menu")],
    ])


@router.message(CommandStart())
async def cmd_start(message: Message, session: AsyncSession, command: CommandObject = None):
    """Handle /start — только API ключ, без создания кошелька."""
    try:
        user, wallet, has_wallet = await get_or_create_user(session, message)
    except ProgrammingError as e:
        logger.exception("DB error on /start (likely missing columns)", error=str(e))
        await message.answer(
            "⚠️ Временная ошибка на сервере. Администратору: проверьте логи и выполните миграцию БД (см. DEPLOY.md)."
        )
        return

    if not has_wallet or not wallet:
        text = (
            "👋 <b>Добро пожаловать в Trader Moe Bot!</b>\n\n"
            "Я умею находить самые эффективные стратегии для алгоритмической торговли\n\n"
            "Чтобы начать:\n"
            "1️⃣ Пополните баланс на <a href='https://app.hyperliquid.xyz'>app.hyperliquid.xyz</a>\n"
            "   <i>(Portfolio → Deposit → USDC from Arbitrum)</i>\n"
            "2️⃣ Создайте API ключ с правом <b>только Trading</b>\n"
            "   <i>(Portfolio → API → Create API Wallet)</i>\n"
            "3️⃣ Подключите API KEY — это нужно для алгоритмической торговли Мо"
        )
        reply_markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔑 Подключить API ключ", callback_data="connect_api_key")],
        ])
        await message.answer(text, parse_mode="HTML", reply_markup=reply_markup, disable_web_page_preview=True)
        return

    text = (
        f"👋 <b>С возвращением, {message.from_user.first_name}!</b>\n\n"
        f"📬 <b>Пополняйте этот адрес:</b> <code>{wallet.address}</code>\n"
        f"{_deposit_network_hint()}"
        f"{_withdrawal_hint()}\n\n"
        "Выберите раздел ниже или /help."
    )
    await message.answer(
        text,
        parse_mode="HTML",
        reply_markup=_start_menu_keyboard(),
        disable_web_page_preview=True,
    )


HELP_TEXT = (
    "📖 <b>HL AI Trading Bot — Помощь</b>\n\n"
    "<b>📂 Основные:</b>\n"
    "/start — Главное меню\n"
    "/help — Эта справка\n"
    "/wallet — Управление кошельком (подключить API ключ)\n"
    "/balance — Баланс аккаунта\n\n"
    "<b>📊 Торговля:</b>\n"
    "/strategy — Своя стратегия текстом (1 промпт)\n"
    "/optimize ETH — Подбор готовой стратегии по активу (3 промпта)\n"
    "/mystrategy — Список моих стратегий\n"
    "/positions — Открытые позиции\n\n"
    "<b>🛒 Магазин:</b>\n"
    "/buy — Купить промпты (скидки до 40%)\n\n"
    "<b>👤 Профиль и P&L:</b>\n"
    "/profile — Профиль + P&L сводка\n"
    "/trades — История сделок\n\n"
    "<b>📈 Аналитика:</b>\n"
    "/price BTC — Цена актива\n"
    "/indicators BTC — Индикаторы\n\n"
    "<b>Как начать:</b>\n"
    "1. /start — подключите API ключ (только Trading) в боте\n"
    "2. Пополните баланс на app.hyperliquid.xyz\n"
    "3. Создавайте стратегии: /strategy, /mystrategy"
)


@router.message(Command("help"))
async def cmd_help(message: Message):
    """Handle /help command."""
    await message.answer(HELP_TEXT, parse_mode="HTML")


@router.callback_query(F.data == "open_help")
async def cb_open_help(callback: CallbackQuery):
    """Показать справку по кнопке «Помощь»."""
    await callback.message.edit_text(
        HELP_TEXT,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="◀️ Назад в меню", callback_data="back_to_start")],
        ]),
    )
    await callback.answer()


@router.callback_query(F.data == "back_to_start")
async def cb_back_to_start(callback: CallbackQuery, session: AsyncSession):
    """Вернуться к главному меню (тот же вид, что после /start)."""
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("❌ Нажмите /start", show_alert=True)
        return
    await session.refresh(user, ["wallet"])
    if not user.wallet:
        text = (
            "👋 <b>HL AI Trading Bot</b>\n\n"
            "Чтобы начать: пополните баланс на app.hyperliquid.xyz и подключите API ключ (только Trading)."
        )
        reply_markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔑 Подключить API ключ", callback_data="connect_api_key")],
        ])
    else:
        wallet = user.wallet
        addr_line = f"📬 <b>Пополняйте этот адрес:</b> <code>{wallet.address}</code>\n" if wallet.wallet_type == "api_key" else f"📬 <b>Адрес:</b> <code>{wallet.address}</code>\n"
        deposit_hint = f"{_deposit_network_hint()}" if wallet.wallet_type == "api_key" else ""
        withdrawal_line = _withdrawal_hint() if wallet.wallet_type == "api_key" else ""
        text = (
            f"👋 <b>С возвращением, {callback.from_user.first_name}!</b>\n\n"
            f"{addr_line}"
            f"{deposit_hint}"
            f"{withdrawal_line}\n\n"
            "Выберите раздел ниже или /help."
        )
        reply_markup = _start_menu_keyboard()
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=reply_markup)
    await callback.answer()


@router.message(Command("add"))
async def cmd_add_prompts(message: Message, session: AsyncSession, command: CommandObject | None = None):
    """Admin-only: add prompts to user by Telegram ID."""
    if not message.from_user or message.from_user.id != ADMIN_TELEGRAM_ID:
        await message.answer("❌ Недостаточно прав")
        return

    if not command or not command.args:
        await message.answer("❌ Формат: /add <tg_id> [amount]")
        return

    parts = command.args.split()
    if len(parts) not in (1, 2):
        await message.answer("❌ Формат: /add <tg_id> [amount]")
        return

    try:
        tg_id = int(parts[0])
        amount = int(parts[1]) if len(parts) == 2 else 1
    except ValueError:
        await message.answer("❌ Неверный формат ID или количества")
        return

    if tg_id <= 0 or amount <= 0:
        await message.answer("❌ ID и количество должны быть положительными")
        return

    result = await session.execute(
        select(User).where(User.telegram_id == tg_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        await message.answer("❌ Пользователь не найден")
        return

    user.free_prompts_remaining += amount
    await session.commit()

    await message.answer(
        f"✅ Начислено {amount} промптов пользователю {tg_id}. "
        f"Теперь: {user.free_prompts_remaining}"
    )


@router.message(Command("wallet"))
async def cmd_wallet(message: Message, session: AsyncSession):
    """Handle /wallet command — show wallet info."""
    result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = result.scalar_one_or_none()

    if not user or not user.wallet:
        text = (
            "💼 <b>Кошелёк</b>\n\n"
            "Подключите API ключ Hyperliquid (только торговля).\n"
            "Пополняйте баланс на app.hyperliquid.xyz."
        )
        await message.answer(
            text,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔑 Подключить API ключ", callback_data="connect_api_key")],
            ]),
            disable_web_page_preview=True,
        )
        return

    wallet = user.wallet
    wallet_type_label = "Генерируемый кошелёк" if wallet.wallet_type == "generated" else "API ключ"
    addr_line = f"📬 <b>Пополняйте этот адрес:</b> <code>{wallet.address}</code>\n" if wallet.wallet_type == "api_key" else f"📬 <b>Адрес:</b> <code>{wallet.address}</code>\n"
    deposit_hint = f"{_deposit_network_hint()}\n\n" if wallet.wallet_type == "api_key" else ""
    show_wc = _show_wc_builder(user)
    need_builder = (
        wallet.wallet_type == "api_key"
        and not wallet.builder_approved
        and settings.HL_BUILDER_ADDRESS
    )
    if show_wc:
        builder_hint = (
            "\n\n⚠️ <b>Разрешение на builder fee</b>\n"
            "Чтобы бот мог выставлять ордера, один раз нужно выдать разрешение. "
            "Нажмите кнопку ниже и подпишите запрос в MetaMask или Rabby тем же кошельком, которым заходите на Hyperliquid."
        )
    elif need_builder:
        builder_hint = (
            "\n\n⚠️ <b>Разрешение на builder fee</b>\n"
            "Чтобы бот мог выставлять ордера, нужно выдать разрешение. Подпись через бота пока недоступна."
        )
    else:
        builder_hint = ""
    text = (
        "💼 <b>Кошелёк</b>\n\n"
        f"{addr_line}"
        f"{deposit_hint}"
        f"🔐 <b>Тип:</b> {wallet_type_label}\n"
        f"📊 <b>Бесплатных промптов:</b> {user.free_prompts_remaining}\n\n"
        f"Кнопки ниже.{builder_hint}"
    )
    await message.answer(
        text, parse_mode="HTML",
        reply_markup=await _wallet_keyboard_for_user(session, user.id, user.wallet.wallet_type if user.wallet else None, show_sign_builder_wc=show_wc),
    )


@router.message(Command("export_key"))
async def cmd_export_key(message: Message, session: AsyncSession):
    """Handle /export_key — ask for confirmation before showing key."""
    result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = result.scalar_one_or_none()

    if not user or not user.wallet:
        await message.answer("❌ Кошелёк не найден. Нажмите /start.")
        return

    if user.wallet.wallet_type != "generated":
        await message.answer(
            "ℹ️ Вы используете API ключ. Экспорт доступен только для генерируемых кошельков."
        )
        return

    text = (
        "⚠️ <b>ВНИМАНИЕ: Экспорт приватного ключа</b>\n\n"
        "Приватный ключ даёт <b>полный доступ</b> к вашему кошельку.\n\n"
        "❗ <b>Никому не отправляйте ключ!</b>\n"
        "❗ После экспорта рекомендуем сменить кошелёк в боте.\n\n"
        "Вы уверены?"
    )
    await message.answer(
        text, parse_mode="HTML", reply_markup=confirm_export_keyboard(),
    )


# ── Callback handlers ───────────────────────────────────────────


@router.callback_query(F.data == "confirm_export_key")
async def cb_confirm_export(callback: CallbackQuery, session: AsyncSession):
    """Actually show the private key after confirmation."""
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()

    if not user or not user.wallet or user.wallet.wallet_type != "generated":
        await callback.answer("❌ Ошибка", show_alert=True)
        return

    try:
        secret = decrypt_private_key(user.wallet.encrypted_key)
        private_key = secret.get_secret_value()

        text = (
            "🔑 <b>Ваш приватный ключ:</b>\n\n"
            f"<code>{private_key}</code>\n\n"
            "⚠️ Сохраните его в безопасном месте.\n"
            "Это сообщение будет удалено через 60 секунд."
        )

        # Edit the confirmation message to show the key
        await callback.message.edit_text(
            text, parse_mode="HTML", reply_markup=back_to_menu_keyboard(),
        )
        await callback.answer()

        logger.info(
            "Private key exported",
            user_id=user.id,
            telegram_id=callback.from_user.id,
        )
    except Exception as e:
        logger.error("Failed to export key", error=str(e))
        await callback.answer("❌ Ошибка расшифровки", show_alert=True)


@router.callback_query(F.data == "cancel_export_key")
async def cb_cancel_export(callback: CallbackQuery):
    """Cancel key export."""
    await callback.message.edit_text("✅ Экспорт отменён.")
    await callback.answer()


@router.callback_query(F.data == "copy_address")
async def cb_copy_address(callback: CallbackQuery, session: AsyncSession):
    """Copy address callback — show address again for easy copy."""
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()

    if not user or not user.wallet:
        await callback.answer("❌ Кошелёк не найден", show_alert=True)
        return

    await callback.answer(
        f"Адрес: {user.wallet.address}",
        show_alert=True,
    )


@router.callback_query(F.data == "export_key")
async def cb_export_key(callback: CallbackQuery, session: AsyncSession):
    """Export key button from wallet menu."""
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()

    if not user or not user.wallet:
        await callback.answer("❌ Кошелёк не найден", show_alert=True)
        return

    if user.wallet.wallet_type != "generated":
        await callback.answer(
            "API ключ нельзя экспортировать через бота", show_alert=True,
        )
        return

    text = (
        "⚠️ <b>ВНИМАНИЕ: Экспорт приватного ключа</b>\n\n"
        "Приватный ключ даёт <b>полный доступ</b> к вашему кошельку.\n\n"
        "❗ <b>Никому не отправляйте ключ!</b>\n"
        "❗ После экспорта рекомендуем сменить кошелёк в боте.\n\n"
        "Вы уверены?"
    )
    await callback.message.edit_text(
        text, parse_mode="HTML", reply_markup=confirm_export_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data == "main_menu")
async def cb_main_menu(callback: CallbackQuery, session: AsyncSession):
    """Return to main wallet menu."""
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()

    if not user or not user.wallet:
        text = (
            "💼 <b>Кошелёк</b>\n\n"
            "Подключите API ключ Hyperliquid (только торговля).\n"
            "Пополняйте баланс на app.hyperliquid.xyz."
        )
        await callback.message.edit_text(
            text,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔑 Подключить API ключ", callback_data="connect_api_key")],
            ]),
            disable_web_page_preview=True,
        )
        await callback.answer()
        return

    wallet = user.wallet
    wallet_type_label = "Генерируемый кошелёк" if wallet.wallet_type == "generated" else "API ключ"
    addr_line = f"📬 <b>Пополняйте этот адрес:</b> <code>{wallet.address}</code>\n" if wallet.wallet_type == "api_key" else f"📬 <b>Адрес:</b> <code>{wallet.address}</code>\n"
    deposit_hint = f"{_deposit_network_hint()}\n\n" if wallet.wallet_type == "api_key" else ""
    show_wc = _show_wc_builder(user)
    need_builder = (
        wallet.wallet_type == "api_key"
        and not wallet.builder_approved
        and settings.HL_BUILDER_ADDRESS
    )
    if show_wc:
        builder_hint = (
            "\n\n⚠️ <b>Разрешение на builder fee</b>\n"
            "Чтобы бот мог выставлять ордера, один раз нужно выдать разрешение. "
            "Нажмите кнопку ниже и подпишите запрос в MetaMask или Rabby тем же кошельком, которым заходите на Hyperliquid."
        )
    elif need_builder:
        builder_hint = (
            "\n\n⚠️ <b>Разрешение на builder fee</b>\n"
            "Чтобы бот мог выставлять ордера, нужно выдать разрешение. Подпись через бота пока недоступна."
        )
    else:
        builder_hint = ""
    text = (
        "💼 <b>Кошелёк</b>\n\n"
        f"{addr_line}"
        f"{deposit_hint}"
        f"🔐 <b>Тип:</b> {wallet_type_label}\n\n"
        f"Кнопки ниже.{builder_hint}"
    )
    await callback.message.edit_text(
        text, parse_mode="HTML",
        reply_markup=await _wallet_keyboard_for_user(session, user.id, user.wallet.wallet_type if user.wallet else None, show_sign_builder_wc=show_wc),
    )
    await callback.answer()


