"""ساخت Application و ثبت هندلرها (الگوی ربات آپلودر + POPIC)."""

import asyncio
import html
import logging
import re

from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from .config import config
from .constants import (
    MENU_ADD,
    MENU_BACKUP,
    MENU_PANEL,
    MENU_POSTS,
    SETTINGS_BUTTON,
)
from .database import db
from .handlers.base import (
    handle_backup,
    open_channel_panel,
    open_posts_panel,
    open_settings,
    start,
    start_manual_post,
)
from .handlers.channel import handle_channel_edit, handle_channel_post
from .handlers.inputs import handle_text_input
from .handlers.posts import dispatch_callback
from .services.channel_panel import handle_panel_callback
from .services.scheduler import scheduler_loop

logger = logging.getLogger(__name__)


def _menu_filter(text: str):
    return filters.Regex(f"^{re.escape(text)}$") & filters.ChatType.PRIVATE


async def _post_init(application: Application) -> None:
    application.bot_data["_scheduler_task"] = asyncio.create_task(
        scheduler_loop(application)
    )


async def _post_shutdown(application: Application) -> None:
    task = application.bot_data.pop("_scheduler_task", None)
    if task is not None and not task.done():
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


async def _error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("خطای هندلر", exc_info=context.error)
    if config.OWNER_ID is None:
        return
    try:
        text = html.escape(str(context.error)[:500])
        await context.bot.send_message(
            chat_id=config.OWNER_ID,
            text=f"⚠️ <b>خطای غیرمنتظره در POPFlow:</b>\n<code>{text}</code>",
            parse_mode="HTML",
        )
    except Exception:  # noqa: BLE001
        logger.debug("ارسال گزارش خطا به مالک ناموفق بود", exc_info=True)


def build_application() -> Application:
    application = (
        Application.builder()
        .token(config.BOT_TOKEN)
        .connect_timeout(30)
        .read_timeout(30)
        .write_timeout(30)
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )

    # ------------------------------------------------------------------
    #  دستور /start
    # ------------------------------------------------------------------
    application.add_handler(CommandHandler("start", start))

    # ------------------------------------------------------------------
    #  دکمه‌های منوی اصلی (پنل‌ها)
    # ------------------------------------------------------------------
    application.add_handler(
        MessageHandler(_menu_filter(MENU_POSTS), open_posts_panel)
    )
    application.add_handler(
        MessageHandler(_menu_filter(MENU_PANEL), open_channel_panel)
    )
    application.add_handler(
        MessageHandler(_menu_filter(MENU_ADD), start_manual_post)
    )
    application.add_handler(
        MessageHandler(_menu_filter(MENU_BACKUP), handle_backup)
    )
    application.add_handler(
        MessageHandler(_menu_filter(SETTINGS_BUTTON), open_settings)
    )

    # ------------------------------------------------------------------
    #  پیام‌های چنل تست (تشخیص پست + ویرایش خودکار)
    # ------------------------------------------------------------------
    application.add_handler(
        MessageHandler(
            filters.UpdateType.CHANNEL_POSTS & filters.ChatType.CHANNEL,
            handle_channel_post,
        )
    )
    application.add_handler(
        MessageHandler(
            filters.UpdateType.EDITED_CHANNEL_POSTS & filters.ChatType.CHANNEL,
            handle_channel_edit,
        )
    )

    # ------------------------------------------------------------------
    #  دکمه‌های پنل چنل تست (قبل از دیسپچر عمومی ثبت می‌شوند)
    # ------------------------------------------------------------------
    application.add_handler(
        CallbackQueryHandler(handle_panel_callback, pattern=r"^cp:")
    )

    # ------------------------------------------------------------------
    #  دیسپچر عمومی دکمه‌های اینلاین (پی‌وی + پاپ‌آپ کانال)
    # ------------------------------------------------------------------
    application.add_handler(CallbackQueryHandler(dispatch_callback))

    # ------------------------------------------------------------------
    #  ورودی‌های متنی جریان‌ها (آخر از همه تا دکمه‌های منو مقدم باشند)
    # ------------------------------------------------------------------
    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE,
            handle_text_input,
        )
    )
    # فورواردها هم در جریان «ثبت دستی» و «لینک عکس» و «تنظیمات» ورودی‌اند
    application.add_handler(
        MessageHandler(
            filters.FORWARDED & ~filters.COMMAND & filters.ChatType.PRIVATE,
            handle_text_input,
        )
    )
    application.add_handler(
        MessageHandler(
            filters.PHOTO & filters.ChatType.PRIVATE,
            handle_text_input,
        )
    )

    application.add_error_handler(_error_handler)
    return application