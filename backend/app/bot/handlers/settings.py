"""
Settings handlers — API key connection (Variant B).

Allows advanced users to connect their own Hyperliquid API wallet
instead of using the generated custodial wallet.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import structlog
from pathlib import Path

import qrcode
from aiogram import Bot, Router, F
from aiogram.types import BufferedInputFile, CallbackQuery, Message
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.user import User
from app.models.wallet import Wallet
from app.core.wallet_manager import encrypt_key
from app.core.hyperliquid import get_max_builder_fee, submit_builder_fee_signature
from app.utils.builder_fee_token import build_hl_approve_token
from app.bot.keyboards import api_key_cancel_keyboard, wallet_keyboard
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

# Path to WalletConnect sign script (backend/wc_sign/sign.js)
_WC_SIGN_DIR = Path(__file__).resolve().parents[3] / "wc_sign"
_WC_SIGN_SCRIPT = _WC_SIGN_DIR / "sign.js"

logger = structlog.get_logger()
router = Router()


def _settings_keyboard(risk_on_enabled: bool, has_api_key: bool = False) -> InlineKeyboardMarkup:
    risk_text = "Risk-on: ✅ Вкл" if risk_on_enabled else "Risk-on: Выкл"
    rows = []
    if not has_api_key:
        rows.append([InlineKeyboardButton(text="🔑 Подключить API ключ", callback_data="connect_api_key")])
    else:
        rows.append([InlineKeyboardButton(text="🔓 Сбросить подключение кошелька", callback_data="reset_wallet_setup")])
    rows.append([InlineKeyboardButton(text=risk_text, callback_data="risk_on_toggle")])
    rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _wallet_keyboard_for_user(
    session: AsyncSession,
    user_id: int,
    wallet_type: str | None = None,
    show_sign_builder_wc: bool = False,
):
    show_claim = settings.USE_TESTNET
    return wallet_keyboard(
        show_claim_testnet=show_claim,
        show_change_main_address=(wallet_type == "api_key"),
        show_sign_builder_wc=show_sign_builder_wc,
    )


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
    """Show settings menu: API key (if not connected), Risk-on toggle."""
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id).options(
            selectinload(User.wallet)
        )
    )
    user = result.scalar_one_or_none()
    if not user:
        await callback.message.edit_text("Сначала отправьте /start")
        await callback.answer()
        return
    has_api_key = user.wallet is not None and user.wallet.wallet_type == "api_key"
    enabled = getattr(user, "risk_on_enabled", False)
    pct = getattr(user, "risk_on_position_size_pct", None)
    pct_str = f"{pct}%" if pct is not None else "5%"
    api_key_line = "" if has_api_key else "🔑 <b>API ключ</b> — подключите свой кошелёк Hyperliquid (только торговля).\n\n"
    text = (
        "⚙️ <b>Настройки</b>\n\n"
        f"{api_key_line}"
        "⚡ <b>Risk-on</b>\n"
        "• <b>Когда срабатывает:</b> только в дни с сильным движением BTC: изменение цены за последнюю закрытую дневную свечу по модулю ≥ 5%.\n"
        "• <b>Что делает:</b> открывает одну дополнительную позицию (long при росте, short при падении) с плечом 25–50x.\n"
        f"• <b>Размер позиции:</b> {pct_str} от свободного баланса портфеля (можно изменить в настройках)."
    )
    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=_settings_keyboard(enabled, has_api_key=has_api_key),
    )
    await callback.answer()


@router.callback_query(F.data == "risk_on_toggle")
async def cb_risk_on_toggle(callback: CallbackQuery, session: AsyncSession):
    """Toggle Risk-on on/off."""
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id).options(
            selectinload(User.wallet)
        )
    )
    user = result.scalar_one_or_none()
    if not user:
        await callback.answer("Сначала /start", show_alert=True)
        return
    user.risk_on_enabled = not getattr(user, "risk_on_enabled", False)
    await session.commit()
    has_api_key = user.wallet is not None and user.wallet.wallet_type == "api_key"
    enabled = user.risk_on_enabled
    pct = getattr(user, "risk_on_position_size_pct", None)
    pct_str = f"{pct}%" if pct is not None else "по умолчанию"
    api_key_line = "" if has_api_key else "🔑 <b>API ключ</b> — подключите свой кошелёк Hyperliquid (только торговля).\n\n"
    text = (
        "⚙️ <b>Настройки</b>\n\n"
        f"{api_key_line}"
        "⚡ <b>Risk-on</b> — в исключительные дни (сильный дневной ход по BTC) бот дополнительно "
        "открывает одну позицию (long/short) с плечом 25x. Размер позиции: " + pct_str + "."
    )
    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=_settings_keyboard(enabled, has_api_key=has_api_key),
    )
    await callback.answer("Risk-on " + ("включён" if enabled else "выключен"))


@router.callback_query(F.data == "reset_wallet_setup")
async def cb_reset_wallet_setup(callback: CallbackQuery, session: AsyncSession):
    """Ask confirmation to reset wallet connection (API key + address)."""
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id).options(
            selectinload(User.wallet)
        )
    )
    user = result.scalar_one_or_none()
    if not user or not user.wallet or user.wallet.wallet_type != "api_key":
        await callback.answer("Нет подключённого API ключа", show_alert=True)
        return
    await callback.message.edit_text(
        "🔓 <b>Сбросить подключение кошелька?</b>\n\n"
        "Будет удалён API ключ и адрес для депозитов. После сброса можно заново подключить API ключ в настройках.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Да, сбросить", callback_data="reset_wallet_confirm")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="settings")],
        ]),
    )
    await callback.answer()


@router.callback_query(F.data == "reset_wallet_confirm")
async def cb_reset_wallet_confirm(callback: CallbackQuery, session: AsyncSession):
    """Delete wallet and clear wallet_type so user can set up again."""
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id).options(
            selectinload(User.wallet)
        )
    )
    user = result.scalar_one_or_none()
    if not user or not user.wallet:
        await callback.answer("Кошелёк уже отключён", show_alert=True)
        await callback.message.edit_text(
            "⚙️ <b>Настройки</b>\n\n"
            "🔑 <b>API ключ</b> — подключите свой кошелёк Hyperliquid (только торговля).\n\n"
            "⚡ <b>Risk-on</b> — в исключительные дни бот открывает одну дополнительную позицию.",
            parse_mode="HTML",
            reply_markup=_settings_keyboard(getattr(user, "risk_on_enabled", False), has_api_key=False),
        )
        return
    wallet = user.wallet
    await session.delete(wallet)
    user.wallet_type = "generated"
    await session.commit()
    logger.info("Wallet reset by user", user_id=user.id, telegram_id=callback.from_user.id)
    await callback.message.edit_text(
        "✅ <b>Подключение сброшено.</b>\n\n"
        "Можете снова подключить API ключ: Настройки → Подключить API ключ.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⚙️ Настройки", callback_data="settings")],
            [InlineKeyboardButton(text="◀️ В меню", callback_data="main_menu")],
        ]),
    )
    await callback.answer()


@router.callback_query(F.data == "connect_api_key")
async def cb_connect_api_key(callback: CallbackQuery, state: FSMContext):
    """Start API key connection flow."""
    app_url = _app_hyperliquid_url()
    text = (
        "🔑 <b>Подключение через API ключ</b>\n\n"
        "<b>Инструкция:</b>\n"
        f"1. Откройте <a href='{app_url}'>{app_url.replace('https://', '')}</a>\n"
        "2. Portfolio → API → Create API Wallet\n"
        "3. Скопируйте <b>PRIVATE API KEY</b> (он будет показан только один раз при создании ключа).\n"
        "4. Отправьте его сюда\n\n"
        "⚠️ <b>Внимание! Требуется только ключ от API WALLET</b>\n"
        "API wallet может только торговать.\n"
        "Он НЕ может выводить ваши средства.\n\n"
        "Отправьте API Private Key:"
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
        "✅ API Private Key принят.\n\n"
        "Теперь укажите <b>адрес основного аккаунта</b> Hyperliquid — адрес для депозита на Hyperliquid.\n\n"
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


def _extract_eth_address(text: str) -> str | None:
    """Extract first 0x + 40 hex address from message (handles extra text)."""
    if not text or not text.strip():
        return None
    match = re.search(r"0x[0-9a-fA-F]{40}\b", text.strip())
    return match.group(0) if match else None


@router.message(APIKeyStates.waiting_for_main_address)
async def process_main_address(message: Message, state: FSMContext, session: AsyncSession):
    """Save wallet with main account address (for balance/trading) and API secret."""
    if not message.text:
        await message.answer(
            "Отправьте адрес текстом (0x и 40 символов).",
            reply_markup=api_key_cancel_keyboard(),
        )
        return

    main_address = _extract_eth_address(message.text)
    if not main_address:
        await message.answer(
            "❌ В сообщении не найден адрес (0x + 40 hex-символов).\n"
            "Отправьте только адрес, например: 0x1234...abcd\n"
            "Попробуйте ещё раз или отмените:",
            reply_markup=api_key_cancel_keyboard(),
        )
        return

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

    # Разрешение на builder подписывает кошелёк, которым пользователь подключается к HL (3).
    # Этого адреса у нас нет до подписи через WC; адрес для депозитов (1) — не то же самое.
    wallet = (await session.execute(select(Wallet).where(Wallet.user_id == user.id))).scalar_one_or_none()
    builder_ok = False
    if wallet and settings.HL_BUILDER_ADDRESS and wallet.builder_signer_address:
        fee = await asyncio.to_thread(
            get_max_builder_fee, wallet.builder_signer_address, settings.HL_BUILDER_ADDRESS
        )
        if fee is not None and fee > 0:
            wallet.builder_approved = True
            await session.commit()
            builder_ok = True
            logger.info("Builder fee already approved (checked via API)", user_id=user.id)

    logger.info(
        "API key connected",
        user_id=user.id,
        telegram_id=message.from_user.id,
        main_address_short=f"{main_address[:6]}...{main_address[-4:]}",
    )

    _net = "Arbitrum One (Testnet)" if settings.USE_TESTNET else "Arbitrum One"
    _token = "USDC (testnet), минимум 5 USDC" if settings.USE_TESTNET else "USDC (native), минимум 5 USDC"
    app_url = _app_hyperliquid_url()
    text = (
        "✅ <b>API ключ подключён!</b>\n\n"
        f"📬 <b>Пополняйте этот адрес:</b> <code>{main_address}</code>\n"
        f"🌐 <b>Сеть:</b> {_net}\n"
        f"💵 <b>Токен:</b> {_token}\n\n"
        f"Для вывода используйте интерфейс <a href=\"{app_url}\">Hyperliquid</a>."
    )
    if settings.HL_BUILDER_ADDRESS:
        if builder_ok:
            text += "\n\n✅ Разрешение на builder fee (Ai Strat) уже есть."
        else:
            text += (
                "\n\n⚠️ <b>Один раз подпишите разрешение на builder fee</b> — тем кошельком, "
                "которым вы подключаетесь к Hyperliquid (app.hyperliquid.xyz). "
                "Нажмите кнопку ниже и подпишите запрос в MetaMask или Rabby."
            )
    show_wc = (
        settings.HL_BUILDER_ADDRESS
        and (settings.APP_PUBLIC_URL or settings.WALLETCONNECT_PROJECT_ID)
        and not builder_ok
    )
    await message.answer(
        text,
        parse_mode="HTML",
        reply_markup=await _wallet_keyboard_for_user(session, user.id, "api_key", show_sign_builder_wc=show_wc),
        disable_web_page_preview=True,
    )


async def _run_wc_builder_sign(
    bot: Bot,
    chat_id: int,
    user_id: int,
    wallet_id: int,
) -> None:
    """Background: run Node WC script, send URI to user, then submit signature and update DB."""
    from app.db.session import async_session_factory

    env = {
        "BUILDER": settings.HL_BUILDER_ADDRESS,
        "WALLETCONNECT_PROJECT_ID": settings.WALLETCONNECT_PROJECT_ID,
    }
    if settings.USE_TESTNET:
        env["TESTNET"] = "1"
    if not _WC_SIGN_SCRIPT.exists():
        await bot.send_message(chat_id, "❌ Скрипт подписи не найден (wc_sign).")
        return
    import os
    logger.info("wc_builder_sign start", user_id=user_id, wallet_id=wallet_id)
    try:
        proc = await asyncio.create_subprocess_exec(
            "node",
            "sign.js",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(_WC_SIGN_DIR),
            env={**os.environ, **env},
        )
        uri_line = await proc.stdout.readline()
        uri = uri_line.decode().strip()
        if not uri or not uri.startswith("wc:"):
            err = (await proc.stderr.read()).decode() if proc.stderr else "No URI"
            logger.warning("wc_builder_sign no URI", stderr=err[:500])
            await bot.send_message(chat_id, f"❌ Ошибка: {err[:300]}")
            return
        logger.info("wc_builder_sign URI sent, waiting for signature", user_id=user_id)
        qr = qrcode.QRCode(version=1, box_size=6, border=2)
        qr.add_data(uri)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        caption = (
            "🦊 Подключите тот же кошелёк, которым заходите на Hyperliquid. Ссылка для подключения (скопируйте при необходимости):\n\n"
            f"<code>{uri}</code>"
        )
        photo = BufferedInputFile(buf.getvalue(), filename="walletconnect.png")
        await bot.send_photo(
            chat_id,
            photo=photo,
            caption=caption,
            parse_mode="HTML",
        )
        steps_text = (
            "⚠️ <b>Переключитесь на Arbitrum Sepolia (421614) до сканирования QR.</b> "
            "Сеть фиксируется в момент подключения (когда вы нажимаете «Подключить» в MetaMask), а не при подписи. "
            "Если уже подключались — отмените в кошельке, выберите Sepolia и нажмите «Выдать разрешение» в боте снова (новый QR).\n\n"
            "📱 <b>Rabby в телефоне</b>\n"
            "1. Меню/профиль → <b>Сети</b> → выберите <b>Arbitrum Sepolia</b>. Нет в списке? Добавьте: RPC https://arbitrum-sepolia-rpc.publicnode.com, ID 421614.\n"
            "2. Убедитесь, что сверху выбрана именно <b>Arbitrum Sepolia</b>.\n"
            "3. Только теперь откройте сканер QR и отсканируйте код выше → подтвердите и подпишите.\n\n"
            "🖥 <b>Rabby в браузере</b>\n"
            "1. Rabby → <b>Ещё</b> → <b>Встроенные сети</b> / <b>Добавить сеть</b> → выберите или добавьте <b>Arbitrum Sepolia</b> (ID 421614).\n"
            "2. Убедитесь, что активная сеть — <b>Arbitrum Sepolia</b>.\n"
            "3. Ещё → <b>WalletConnect</b> → вставьте ссылку (wc:...) из сообщения выше → подтвердите и подпишите.\n\n"
            "Ошибка «active chainId is different» = в кошельке была выбрана другая сеть (например Arbitrum One). Нужна именно 421614."
        )
        await bot.send_message(chat_id, steps_text, parse_mode="HTML")
        # Ждём подпись (до 2 минут); не ждём proc.wait() — иначе pipe может закрыться до readline
        try:
            json_line = await asyncio.wait_for(proc.stdout.readline(), timeout=120.0)
        except asyncio.TimeoutError:
            await proc.kill()
            await bot.send_message(chat_id, "⏱ Время ожидания подписи истекло (2 мин). Попробуйте снова.")
            return
        await proc.wait()
        out = (json_line or b"").decode().strip()
        if not out:
            stderr = (await proc.stderr.read()).decode().strip() if proc.stderr else ""
            logger.warning("wc_builder_sign empty stdout", user_id=user_id, stderr=stderr[:800])
            msg = "⏱ Подпись не получена (таймаут или отмена). Попробуйте снова."
            if stderr:
                msg += "\n\nДиагностика: " + stderr[:400].replace("\n", " ")
            if "active chainId" in stderr or "chainId" in stderr.lower():
                msg += (
                    "\n\n💡 Выберите сеть **Arbitrum Sepolia (421614)** в кошельке **до** сканирования QR и нажатия «Подключить». "
                    "Затем заново нажмите «Выдать разрешение» в боте и отсканируйте новый QR."
                )
            if "Wrong chain at connection" in stderr or "Session is " in stderr:
                msg += (
                    "\n\n💡 В момент подключения в кошельке была другая сеть (не 421614). "
                    "Переключитесь на Arbitrum Sepolia, нажмите «Выдать разрешение» снова и отсканируйте новый QR."
                )
            await bot.send_message(chat_id, msg)
            return
        try:
            data = json.loads(out)
        except json.JSONDecodeError:
            logger.warning("wc_builder_sign invalid JSON", user_id=user_id, out_preview=out[:200])
            await bot.send_message(chat_id, "❌ Неверный ответ от кошелька.")
            return
        sig = data.get("signature")
        nonce = data.get("nonce")
        if not sig or nonce is None:
            await bot.send_message(chat_id, "❌ В подписи нет данных.")
            return
        hyperliquid_chain = "Testnet" if settings.USE_TESTNET else "Mainnet"
        logger.info("wc_builder_sign got signature, submitting to HL", user_id=user_id, nonce=nonce, signer=data.get("address", "")[:14])
        result = await asyncio.to_thread(
            submit_builder_fee_signature,
            sig,
            nonce,
            settings.HL_BUILDER_ADDRESS,
            hyperliquid_chain,
        )
        if not result:
            logger.warning("wc_builder_sign HL submit failed", user_id=user_id)
            await bot.send_message(chat_id, "❌ Не удалось отправить разрешение в Hyperliquid. Попробуйте позже.")
            return
        signer_address = (data.get("address") or "").strip().lower()
        if signer_address and not signer_address.startswith("0x"):
            signer_address = "0x" + signer_address
        async with async_session_factory() as session:
            w = (await session.execute(select(Wallet).where(Wallet.id == wallet_id))).scalar_one_or_none()
            if w:
                w.builder_approved = True
                if signer_address:
                    w.builder_signer_address = signer_address
                await session.commit()
        await bot.send_message(chat_id, "✅ Разрешение на builder fee выдано. Бот может выставлять ордера.")
    except Exception as e:
        logger.exception("wc_builder_sign failed", user_id=user_id, error=str(e))
        await bot.send_message(chat_id, f"❌ Ошибка: {e!s}"[:400])


@router.callback_query(F.data == "sign_builder_wc")
async def cb_sign_builder_wc(callback: CallbackQuery, session: AsyncSession):
    """Start builder fee sign: prefer web link (one click in browser), else WalletConnect."""
    result = await session.execute(
        select(User).where(User.telegram_id == callback.from_user.id)
    )
    user = result.scalar_one_or_none()
    if not user or not user.wallet or user.wallet.wallet_type != "api_key":
        await callback.answer("Доступно только для API ключа", show_alert=True)
        return
    if not settings.HL_BUILDER_ADDRESS:
        await callback.answer("Builder fee не настроен", show_alert=True)
        return
    if not settings.APP_PUBLIC_URL and not settings.WALLETCONNECT_PROJECT_ID:
        await callback.answer(
            "Подпись через кошелёк пока недоступна. Обратитесь к администратору бота.",
            show_alert=True,
        )
        return
    await callback.answer()
    # Prefer web page: one link, open in browser, Connect Wallet + Sign (no QR, no WC)
    if settings.APP_PUBLIC_URL:
        token = build_hl_approve_token(callback.from_user.id, user.wallet.id)
        if token:
            p, s = token
            url = f"{settings.APP_PUBLIC_URL.rstrip('/')}/hl-approve?p={p}&s={s}"
            qr = qrcode.QRCode(version=1, box_size=6, border=2)
            qr.add_data(url)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            buf.seek(0)
            await callback.message.answer_photo(
                photo=BufferedInputFile(buf.getvalue(), filename="hl-approve.png"),
                caption=(
                    "🌐 <b>Подпись разрешения на builder fee</b>\n\n"
                    "1. Нажмите кнопку ниже или откройте ссылку в браузере (на устройстве с MetaMask/Rabby).\n"
                    "2. Нажмите «Подключить кошелёк» и при необходимости переключитесь на Arbitrum Sepolia.\n"
                    "3. Нажмите «Подписать разрешение» и подтвердите в кошельке.\n\n"
                    "Ссылку также можно скопировать и открыть в приложении кошелька MetaMask или Rabby — в разделе «Браузер» / «Websites» / «DApps».\n\n"
                    f"<code>{url}</code>"
                ),
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="Открыть и подписать", url=url)],
                ]),
            )
            return
    # Fallback: WalletConnect (QR / paste URI)
    if not _WC_SIGN_SCRIPT.exists():
        await callback.message.answer(
            "Ссылка для подписи недоступна (не задан APP_PUBLIC_URL). Скрипт WalletConnect не найден.",
        )
        return
    await callback.message.answer("⏳ Готовим ссылку для подключения кошелька (MetaMask / Rabby)…")
    asyncio.create_task(
        _run_wc_builder_sign(
            callback.bot,
            callback.message.chat.id,
            user.id,
            user.wallet.id,
        )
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
        reply_markup=await _wallet_keyboard_for_user(
            session,
            user.id,
            wallet.wallet_type,
            show_sign_builder_wc=bool(
                wallet.wallet_type == "api_key"
                and not wallet.builder_approved
                and settings.HL_BUILDER_ADDRESS
                and (settings.APP_PUBLIC_URL or settings.WALLETCONNECT_PROJECT_ID)
            ),
        ),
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
    show_wc = (
        user.wallet
        and user.wallet.wallet_type == "api_key"
        and not user.wallet.builder_approved
        and bool(settings.HL_BUILDER_ADDRESS and (settings.APP_PUBLIC_URL or settings.WALLETCONNECT_PROJECT_ID))
    )
    await message.answer(
        text,
        parse_mode="HTML",
        reply_markup=await _wallet_keyboard_for_user(session, user.id, "api_key", show_sign_builder_wc=show_wc),
        disable_web_page_preview=True,
    )
    logger.info("Main address updated", user_id=user.id, address_short=f"{new_address[:6]}...{new_address[-4:]}")
