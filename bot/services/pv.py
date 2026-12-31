"""مدیریت پیام پنل در پی‌وی — یک پیام واحد که بین صفحه‌ها ویرایش می‌شود."""

import logging
from typing import Optional

from telegram import InlineKeyboardMarkup
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

from ..constants import Msg

logger = logging.getLogger(__name__)

PV_PANEL_KEY = "pv_panel_msg"


async def render_panel(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    text: str,
    markup: InlineKeyboardMarkup,
    *,
    new_message: bool = False,
) -> int:
    """پنل پی‌وی را می‌سازد یا ویرایش می‌کند و آیدی پیام را برمی‌گرداند."""
    message_id: Optional[int] = context.user_data.get(PV_PANEL_KEY)

    if message_id and not new_message:
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                reply_markup=markup,
                parse_mode="HTML",
            )
            return message_id
        except BadRequest as exc:
            if "not modified" in str(exc).lower():
                return message_id
            logger.debug("ویرایش پنل پی‌وی ناموفق بود: %s", exc)
        except TelegramError as exc:
            logger.debug("ویرایش پنل پی‌وی ناموفق بود: %s", exc)

    sent = await context.bot.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=markup,
        parse_mode="HTML",
    )
    context.user_data[PV_PANEL_KEY] = sent.message_id
    return sent.message_id


async def close_panel(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
) -> None:
    """پنل باز پی‌وی را می‌بندد (پیام به «پنل بسته شد» تبدیل می‌شود)."""
    message_id = context.user_data.pop(PV_PANEL_KEY, None)
    if not message_id:
        return
    try:
        await context.bot.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text=Msg.PANEL_CLOSED,
            reply_markup=None,
        )
    except (BadRequest, TelegramError):
        logger.debug("بستن پنل پی‌وی ناموفق بود", exc_info=True)


def clear_flow(context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("flow", None)


def get_flow(context: ContextTypes.DEFAULT_TYPE):
    return context.user_data.get("flow")