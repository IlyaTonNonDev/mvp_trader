"""Inline keyboards for the Telegram bot."""

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def start_keyboard(wallet_address: str) -> InlineKeyboardMarkup:
    """Keyboard shown after /start with new wallet."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="📋 Копировать адрес",
                callback_data="copy_address",
            ),
        ],
        [
            InlineKeyboardButton(
                text="🔑 Подключить через API ключ",
                callback_data="connect_api_key",
            ),
        ],
    ])


def wallet_keyboard(
    show_claim_testnet: bool = True,
    show_change_main_address: bool = False,
    show_sign_builder_wc: bool = False,
) -> InlineKeyboardMarkup:
    """Wallet management keyboard."""
    rows = [
        [
            InlineKeyboardButton(text="👤 Профиль & P&L", callback_data="profile"),
        ],
        [
            InlineKeyboardButton(text="💰 Баланс", callback_data="balance"),
            InlineKeyboardButton(text="📊 Позиции", callback_data="positions"),
        ],
        [
            InlineKeyboardButton(text="📥 Пополнить", callback_data="deposit"),
        ],
        [
            InlineKeyboardButton(text="⚙️ Настройки", callback_data="settings"),
        ],
    ]

    if show_sign_builder_wc:
        rows.insert(-1, [
            InlineKeyboardButton(text="🦊 Выдать разрешение (MetaMask / Rabby)", callback_data="sign_builder_wc"),
        ])

    if show_change_main_address:
        rows.insert(-1, [
            InlineKeyboardButton(text="✏️ Изменить адрес пополнения", callback_data="change_main_address"),
        ])

    if show_claim_testnet:
        rows.insert(3, [
            InlineKeyboardButton(
                text="🧪 Claim 1000 Testnet USDC",
                callback_data="claim_testnet_usdc",
            ),
        ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def confirm_export_keyboard() -> InlineKeyboardMarkup:
    """Confirmation before exporting private key."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="✅ Да, показать ключ",
                callback_data="confirm_export_key",
            ),
        ],
        [
            InlineKeyboardButton(
                text="❌ Отмена",
                callback_data="cancel_export_key",
            ),
        ],
    ])


def back_to_menu_keyboard() -> InlineKeyboardMarkup:
    """Simple 'Back to menu' button."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="◀️ Назад в меню", callback_data="main_menu"),
        ],
    ])


def api_key_cancel_keyboard() -> InlineKeyboardMarkup:
    """Cancel button during API key input flow."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_api_key"),
        ],
    ])


def profile_keyboard(include_detailed_stats: bool = True) -> InlineKeyboardMarkup:
    """Profile menu: Баланс, История сделок, Кошелёк; опционально кнопка «Подробная статистика» (не показывать под самим экраном подробной статистики)."""
    rows = [
        [
            InlineKeyboardButton(text="💰 Баланс", callback_data="balance"),
            InlineKeyboardButton(text="📜 История сделок", callback_data="trade_history"),
        ],
    ]
    if include_detailed_stats:
        rows.append([InlineKeyboardButton(text="📊 Подробная статистика", callback_data="profile_detailed")])
    rows.append([InlineKeyboardButton(text="💼 Кошелёк", callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
