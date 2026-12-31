"""کیبوردهای ربات — رنگ دکمه‌ها و منوی اصلی (الگوی ربات آپلودر)."""

from typing import Optional

from telegram import (
    InlineKeyboardButton,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from .config import config
from .constants import (
    MENU_ADD,
    MENU_BACKUP,
    MENU_PANEL,
    MENU_POSTS,
    SETTINGS_BUTTON,
)

# ---------------------------------------------------------------------------
# رنگ دکمه‌ها (Bot API 9.4 — style: primary/success/danger)
# ---------------------------------------------------------------------------
# قرمز: بازگشت/منوی اصلی/خیر + حذف/لغو/انصراف/رد؛ بقیه سبز
_RED_WORDS = (
    "خیر", "بازگشت", "منوی اصلی", "حذف", "لغو", "انصراف", "رد", "بستن",
)

_RED_TOKENS = ("_del", ":del", "delete", "cancel", "reject", "_no", ":no")


def _infer_style(text: str, callback_data: str = "") -> str:
    if any(word in text for word in _RED_WORDS):
        return "danger"
    if any(token in callback_data for token in _RED_TOKENS):
        return "danger"
    return "success"


def ib(text: str, style: Optional[str] = None, **kwargs):
    """InlineKeyboardButton با رنگ خودکار؛ style صریح مقدم است."""
    if style is None:
        style = _infer_style(text, str(kwargs.get("callback_data") or ""))
    if style:
        kwargs["style"] = style
    return InlineKeyboardButton(text, **kwargs)


MAIN_MENU_ROWS = [
    [MENU_POSTS, MENU_PANEL],
    [MENU_ADD, MENU_BACKUP],
]

MAIN_MENU_STYLES = {
    MENU_POSTS: "success",
    MENU_PANEL: "primary",
    MENU_ADD: "success",
    MENU_BACKUP: "danger",
    SETTINGS_BUTTON: "danger",
}


def _main_menu_row(row: list) -> list:
    return [
        KeyboardButton(text, style=MAIN_MENU_STYLES.get(text, "primary"))
        for text in row
    ]


def main_menu_for(user_id: Optional[int]) -> ReplyKeyboardMarkup:
    """منوی اصلی بر اساس نقش: «تنظیمات» فقط برای مالک نمایش داده می‌شود."""
    rows = [_main_menu_row(row) for row in MAIN_MENU_ROWS]

    if user_id is not None and config.is_owner(user_id):
        rows.append([KeyboardButton(SETTINGS_BUTTON, style="danger")])

    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


CANCEL_FLOW_INLINE = [
    [ib("❌ انصراف", callback_data="flow:cancel", style="danger")],
]