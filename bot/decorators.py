"""دکوراتورهای دسترسی — الگوی ربات آپلودر."""

from functools import wraps
from typing import Any, Callable

from telegram import Update
from telegram.ext import ContextTypes

from .config import config
from .constants import Msg


def owner_only(func: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(func)
    async def wrapper(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        user = update.effective_user

        if not user or not config.is_owner(user.id):
            if update.message:
                await update.message.reply_text(Msg.OWNER_ONLY)
            elif update.callback_query:
                await update.callback_query.answer(Msg.OWNER_ONLY, show_alert=True)
            return None

        return await func(update, context, *args, **kwargs)

    return wrapper


def admin_only(func: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(func)
    async def wrapper(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        user = update.effective_user

        if not user or not config.is_admin(user.id):
            if update.message:
                await update.message.reply_text(Msg.ADMIN_ONLY)
            elif update.callback_query:
                await update.callback_query.answer(Msg.ADMIN_ONLY, show_alert=True)
            return None

        return await func(update, context, *args, **kwargs)

    return wrapper