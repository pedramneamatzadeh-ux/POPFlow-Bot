"""شروع، منوی اصلی، پنل‌ها و بکاپ."""

import io
import logging
import os
import zipfile
from datetime import datetime

from telegram import Update
from telegram.ext import ContextTypes

from ..config import config
from ..constants import (
    MENU_ADD,
    MENU_BACKUP,
    MENU_PANEL,
    MENU_POSTS,
    SETTINGS_BUTTON,
    BOT_VERSION,
    Msg,
)
from ..database import db
from ..decorators import admin_only, owner_only
from ..keyboards import main_menu_for
from ..services.channel_panel import send_or_update_panel
from ..services.pv import close_panel, render_panel
from ..views import build_posts_list_view, build_settings_view

logger = logging.getLogger(__name__)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if user is None:
        return

    name = user.first_name or "ادمین"
    if config.is_owner(user.id):
        text = Msg.WELCOME_OWNER.format(name=name)
    elif config.is_admin(user.id):
        text = Msg.WELCOME_ADMIN.format(name=name)
    else:
        text = Msg.WELCOME_STRANGER

    await update.effective_message.reply_text(
        text,
        reply_markup=main_menu_for(user.id),
        parse_mode="HTML",
    )


async def open_posts_panel(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    context.user_data.pop("flow", None)
    chat_id = update.effective_chat.id
    posts = db.list_posts("all", 0, config.PAGE_SIZE)
    total = db.count_posts("all")
    text, markup = build_posts_list_view(posts, 0, total, "all")
    await render_panel(context, chat_id, text, markup)


async def open_channel_panel(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    ok, message = await send_or_update_panel(context)
    await update.effective_message.reply_text(
        ("✅ " + message) if ok else message
    )


@owner_only
async def open_settings(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    context.user_data.pop("flow", None)
    chat_id = update.effective_chat.id
    text, markup = build_settings_view()
    await render_panel(context, chat_id, text, markup)


@admin_only
async def handle_backup(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    db_path = config.DB_PATH
    if not os.path.isfile(db_path):
        await update.effective_message.reply_text(Msg.BACKUP_FAILED.format(error="فایل دیتابیس پیدا نشد."))
        return

    buffer = io.BytesIO()
    try:
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(db_path, arcname="popflow.db")
            settings_path = os.path.join(os.path.dirname(db_path), ".env.example")
            if os.path.isfile(settings_path):
                archive.write(settings_path, arcname=".env.example")
    except Exception as exc:  # noqa: BLE001
        logger.exception("ساخت بکاپ ناموفق بود")
        await update.effective_message.reply_text(
            Msg.BACKUP_FAILED.format(error=str(exc))
        )
        return

    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    buffer.seek(0)
    buffer.name = f"popflow_backup_{stamp}.zip"
    await update.effective_message.reply_document(
        document=buffer,
        filename=buffer.name,
        caption=f"💾 بکاپ POPFlow — {BOT_VERSION}",
    )
    await update.effective_message.reply_text(Msg.BACKUP_SENT)


async def handle_unknown_text(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    """متن‌های ناشناس در پی‌وی: فقط منوی اصلی را نشان می‌دهد (بدون شلوغی)."""
    message = update.effective_message
    if message is None:
        return
    user = update.effective_user
    await message.reply_text(
        Msg.MAIN_MENU_PROMPT,
        reply_markup=main_menu_for(user.id if user else None),
    )

async def start_manual_post(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    """شروع جریان «ثبت دستی پست» (برای متن‌هایی که خودکار تشخیص داده نمی‌شوند)."""
    from telegram import InlineKeyboardMarkup

    from ..keyboards import ib

    context.user_data.pop("flow", None)
    context.user_data["flow"] = {"kind": "manual_post"}
    await update.effective_message.reply_text(
        Msg.MANUAL_PROMPT,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            [[ib("❌ انصراف", callback_data="flow:cancel", style="danger")]]
        ),
    )
