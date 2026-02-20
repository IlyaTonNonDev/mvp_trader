"""
Settings handlers — API key connection (Variant B).

Allows advanced users to connect their own Hyperliquid API wallet
instead of using the generated custodial wallet.
"""

import structlog
from aiogram import Router, F
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.user import User
from app.models.wallet import Wallet
from app.core.wallet_manager import encrypt_key
from app.bot.keyboards import api_key_cancel_keyboard, wallet_keyboard
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

logger = structlog.get_logger()
router = Router()


def _settings_keyboard(risk_on_enabled: bool) -> InlineKeyboardMarkup:
    risk_text = "Risk-on: ✅ Вкл" if risk_on_enabled else "Risk-on: Выкл"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔑 Подключить API ключ", callback_data="connect_api_key")],
        [InlineKeyboardButton(text=risk_text, callback_data="risk_on_toggle")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="main_menu")],
    ])


async def _wallet_keyboard_for_user(session: AsyncSession, user_id: int, wallet_type: str | None = None):
    show_claim = settings.USE_TESTNET
    return wallet_keyboard(show_claim_testnet=show_claim, show_change_main_address=(wallet_type == "api_key"))


class APIKeyStates(StatesGroup):
    """FSM states for API key input flow."""
    waiting_for_api_key = State()
    waiting_for_main_address = State()
    waiting_for_new_main_address = State()


def _app_hyperliquid_url() -> str:
    """App URL: mainnet or testnet depending on config."""
    return "https://app.hyperliquid-testnet.xyz" if settings.USE_TESTNET else "https://app.hyperliquid.xyz"


@router.callback_query(F.data == "settings")
async def cb_settings(callback: CallbackQuery, session: AsyncSession):
    """Show settings menu: API key, Risk-on toggle."""
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user:
        await callback.message.edit_text("Сначала отправьте /start")
        await callback.answer()
        return
    enabled = getattr(user, "risk_on_enabled", False)
    pct = getattr(user, "risk_on_position_size_pct", None)
    pct_str = f"{pct}%" if pct is not None else "5%"
    text = (
        "⚙️ <b>Настройки</b>\n\n"
        "🔑 <b>API ключ</b> — подключите свой кошелёк Hyperliquid (только торговля).\n\n"
        "⚡ <b>Risk-on</b>\n"
        "• <b>Когда срабатывает:</b> только в дни с сильным движением BTC: изменение цены за последнюю закрытую дневную свечу по модулю ≥ 5%.\n"
        "• <b>Что делает:</b> открывает одну дополнительную позицию (long при росте, short при падении) с плечом 25–50x.\n"
        f"• <b>Размер позиции:</b> {pct_str} от свободного баланса портфеля (можно изменить в настройках)."
    )
    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=_settings_keyboard(enabled),
    )
    await callback.answer()


@router.callback_query(F.data == "risk_on_toggle")
async def cb_risk_on_toggle(callback: CallbackQuery, session: AsyncSession):
    """Toggle Risk-on on/off."""
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("Сначала /start", show_alert=True)
        return
    user.risk_on_enabled = not getattr(user, "risk_on_enabled", False)
    await session.commit()
    enabled = user.risk_on_enabled
    pct = getattr(user, "risk_on_position_size_pct", None)
    pct_str = f"{pct}%" if pct is not None else "по умолчанию"
    text = (
        "⚙️ <b>Настройки</b>\n\n"
        "🔑 <b>API ключ</b> — подключите свой кошелёк Hyperliquid (только торговля).\n\n"
        "⚡ <b>Risk-on</b> — в исключительные дни (сильный дневной ход по BTC) бот дополнительно "
        "открывает одну позицию (long/short) с плечом 25x. Размер позиции: " + pct_str + "."
    )
    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=_settings_keyboard(enabled),
    )
    await callback.answer("Risk-on " + ("включён" if enabled else "выключен"))


@router.callback_query(F.data == "connect_api_key")
async def cb_connect_api_key(callback: CallbackQuery, state: FSMContext):
    """Start API key connection flow."""
    app_url = _app_hyperliquid_url()
    text = (
        "🔑 <b>Подключение через API ключ</b>\n\n"
        "<b>Инструкция:</b>\n"
        f"1. Откройте <a href='{app_url}'>{app_url.replace('https://', '')}</a>\n"
        "2. Portfolio → API → Create API Wallet\n"
        "3. Включите ТОЛЬКО permission <b>\"Trading\"</b>\n"
        "4. Скопируйте <b>API Secret</b> (приватный ключ agent wallet)\n"
        "5. Отправьте его сюда\n"
        "6. Затем укажите <b>адрес основного аккаунта</b> (тот, на который вы вносите средства и к которому привязан этот API ключ)\n\n"
        "⚠️ API wallet может <b>только торговать</b>.\n"
        "Он НЕ может выводить ваши средства.\n\n"
        "Отправьте API Secret:"
    )
    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=api_key_cancel_keyboard(),
        disable_web_page_preview=True,
    )
    await state.set_state(APIKeyStates.waiting_for_api_key)
    await callback.answer()


@router.callback_query(F.data == "cancel_api_key")
async def cb_cancel_api_key(callback: CallbackQuery, state: FSMContext):
    """Cancel API key flow."""
    await state.clear()
    await callback.message.edit_text("✅ Подключение через API ключ отменено.")
    await callback.answer()


@router.message(APIKeyStates.waiting_for_api_key)
async def process_api_key(message: Message, state: FSMContext, session: AsyncSession):
    """Process the API key input from user."""
    api_secret = message.text.strip()

    # Delete the message with the key for security
    try:
        await message.delete()
    except Exception:
        pass  # May fail in some cases, not critical

    # Basic validation: should look like a private key (hex, 64 chars or 0x + 64)
    clean_key = api_secret
    if clean_key.startswith("0x"):
        clean_key = clean_key[2:]

    if len(clean_key) != 64 or not all(c in "0123456789abcdefABCDEF" for c in clean_key):
        await message.answer(
            "❌ Неверный формат API Secret.\n\n"
            "Ключ должен быть hex-строкой (64 символа).\n"
            "Попробуйте ещё раз или отмените:",
            reply_markup=api_key_cancel_keyboard(),
        )
        return

    # Normalize to 0x-prefixed
    if not api_secret.startswith("0x"):
        api_secret = "0x" + api_secret

    # Validate key (derive address to ensure key is valid)
    try:
        import eth_account
        eth_account.Account.from_key(api_secret)
    except Exception:
        await message.answer(
            "❌ Не удалось получить адрес из ключа.\n"
            "Проверьте что вы скопировали правильный API Secret.",
            reply_markup=api_key_cancel_keyboard(),
        )
        return

    encrypted = encrypt_key(api_secret)
    await state.update_data(api_encrypted=encrypted)

    app_url = _app_hyperliquid_url()
    await message.answer(
        "✅ API Secret принят.\n\n"
        "Теперь укажите <b>адрес основного аккаунта</b> Hyperliquid — тот, на который вы вносите средства "
        "и к которому привязан этот API ключ (в app.hyperliquid.xyz это ваш адрес кошелька).\n\n"
        "Отправьте адрес (0x...):",
        parse_mode="HTML",
        reply_markup=api_key_cancel_keyboard(),
        disable_web_page_preview=True,
    )
    await state.set_state(APIKeyStates.waiting_for_main_address)


def _is_valid_eth_address(s: str) -> bool:
    s = s.strip()
    if s.startswith("0x"):
        s = s[2:]
    if len(s) != 40:
        return False
    return all(c in "0123456789abcdefABCDEF" for c in s)


@router.message(APIKeyStates.waiting_for_main_address)
async def process_main_address(message: Message, state: FSMContext, session: AsyncSession):
    """Save wallet with main account address (for balance/trading) and API secret."""
    main_address = message.text.strip()
    if not _is_valid_eth_address(main_address):
        await message.answer(
            "❌ Неверный формат адреса. Нужен Ethereum-адрес (0x + 40 hex-символов).\n"
            "Попробуйте ещё раз или отмените:",
            reply_markup=api_key_cancel_keyboard(),
        )
        return

    main_address = main_address.strip()
    if main_address.startswith("0x"):
        main_address = main_address[2:]
    main_address = "0x" + main_address.lower()

    data = await state.get_data()
    encrypted = data.get("api_encrypted")
    if not encrypted:
        await message.answer("❌ Сессия истекла. Начните подключение заново: нажмите «Подключить API ключ».")
        await state.clear()
        return

    result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user:
        user = User(
            telegram_id=message.from_user.id,
            username=message.from_user.username,
            first_name=message.from_user.first_name,
            last_name=message.from_user.last_name,
            wallet_type="api_key",
        )
        session.add(user)
        await session.flush()

    if user.wallet:
        user.wallet.wallet_type = "api_key"
        user.wallet.address = main_address
        user.wallet.encrypted_key = encrypted
    else:
        wallet = Wallet(
            user_id=user.id,
            wallet_type="api_key",
            address=main_address,
            encrypted_key=encrypted,
        )
        session.add(wallet)

    user.wallet_type = "api_key"
    await session.commit()
    await state.clear()

    logger.info(
        "API key connected",
        user_id=user.id,
        telegram_id=message.from_user.id,
        main_address_short=f"{main_address[:6]}...{main_address[-4:]}",
    )

    _net = "Arbitrum One (Testnet)" if settings.USE_TESTNET else "Arbitrum One"
    _token = "USDC (testnet)" if settings.USE_TESTNET else "USDC (native)"
    text = (
        "✅ <b>API ключ подключён!</b>\n\n"
        f"📬 <b>Пополняйте этот адрес:</b> <code>{main_address}</code>\n"
        f"🌐 <b>Сеть:</b> {_net}\n"
        f"💵 <b>Токен:</b> {_token}\n\n"
        "🔐 <b>Тип:</b> API ключ (non-custodial)\n\n"
        "Баланс и позиции считаются по этому аккаунту. Бот может только торговать.\n"
        "Депозит и вывод — на app.hyperliquid.xyz"
    )
    await message.answer(
        text,
        parse_mode="HTML",
        reply_markup=await _wallet_keyboard_for_user(session, user.id, "api_key"),
        disable_web_page_preview=True,
    )


@router.callback_query(F.data == "change_main_address")
async def cb_change_main_address(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Start flow to change main account address (API-key wallets only)."""
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user or not user.wallet or user.wallet.wallet_type != "api_key":
        await callback.answer("Доступно только для API ключа", show_alert=True)
        return
    await callback.message.edit_text(
        "✏️ <b>Изменить адрес пополнения</b>\n\n"
        "Отправьте новый адрес основного аккаунта Hyperliquid (0x...), "
        "на который вы вносите средства.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_change_address")],
        ]),
    )
    await state.set_state(APIKeyStates.waiting_for_new_main_address)
    await callback.answer()


@router.callback_query(F.data == "cancel_change_address")
async def cb_cancel_change_address(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Cancel change address flow and return to wallet menu."""
    await state.clear()
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user or not user.wallet:
        await callback.message.edit_text("💼 Кошелёк не найден. /start")
        await callback.answer()
        return
    wallet = user.wallet
    _net = "Arbitrum One (Testnet)" if settings.USE_TESTNET else "Arbitrum One"
    _token = "USDC (testnet)" if settings.USE_TESTNET else "USDC (native)"
    addr_line = f"📬 <b>Пополняйте этот адрес:</b> <code>{wallet.address}</code>\n" if wallet.wallet_type == "api_key" else f"📬 <b>Адрес:</b> <code>{wallet.address}</code>\n"
    deposit_hint = f"🌐 <b>Сеть:</b> {_net}\n💵 <b>Токен:</b> {_token}\n\n" if wallet.wallet_type == "api_key" else ""
    text = (
        "💼 <b>Кошелёк</b>\n\n"
        f"{addr_line}"
        f"{deposit_hint}"
        f"🔐 <b>Тип:</b> {'API ключ' if wallet.wallet_type == 'api_key' else 'Генерируемый кошелёк'}\n\n"
        "Кнопки ниже."
    )
    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=await _wallet_keyboard_for_user(session, user.id, wallet.wallet_type),
    )
    await callback.answer()


@router.message(APIKeyStates.waiting_for_new_main_address)
async def process_new_main_address(message: Message, state: FSMContext, session: AsyncSession):
    """Update wallet.address to new main account address."""
    new_address = message.text.strip()
    if not _is_valid_eth_address(new_address):
        await message.answer(
            "❌ Неверный формат. Нужен Ethereum-адрес (0x + 40 hex). Попробуйте ещё раз или нажмите Отмена.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_change_address")],
            ]),
        )
        return
    new_address = new_address.strip()
    if new_address.startswith("0x"):
        new_address = new_address[2:]
    new_address = "0x" + new_address.lower()

    result = await session.execute(
        select(User).where(User.telegram_id == message.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user or not user.wallet or user.wallet.wallet_type != "api_key":
        await state.clear()
        await message.answer("Ошибка: кошелёк не найден или не API ключ.")
        return

    user.wallet.address = new_address
    user.wallet.last_balance_usd = None  # reset so balance monitor doesn't false-notify
    user.wallet.last_balance_checked_at = None
    await session.commit()
    await state.clear()

    _net = "Arbitrum One (Testnet)" if settings.USE_TESTNET else "Arbitrum One"
    _token = "USDC (testnet)" if settings.USE_TESTNET else "USDC (native)"
    text = (
        "✅ <b>Адрес обновлён!</b>\n\n"
        f"📬 <b>Пополняйте этот адрес:</b> <code>{new_address}</code>\n"
        f"🌐 <b>Сеть:</b> {_net}\n"
        f"💵 <b>Токен:</b> {_token}"
    )
    await message.answer(
        text,
        parse_mode="HTML",
        reply_markup=await _wallet_keyboard_for_user(session, user.id, "api_key"),
        disable_web_page_preview=True,
    )
    logger.info("Main address updated", user_id=user.id, address_short=f"{new_address[:6]}...{new_address[-4:]}")
