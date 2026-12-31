"""پنل تنظیمات (فقط مالک) — ادمین‌ها، کانال‌ها، اسلات‌ها، تاگل‌ها و API."""

import io
import logging
import os
import zipfile
from datetime import datetime

from telegram import Update
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

from ..config import config
from ..constants import BOT_VERSION, Msg
from ..database import db
from ..keyboards import ib
from ..services.api_tokens import create_token
from ..services.channel_panel import send_or_update_panel
from ..services.pv import render_panel
from ..utils import (
    normalize_digits,
    normalize_photo_url,
    resolve_chat_target,
    forwarded_user_id,
)
from ..views import (
    build_settings_admins_view,
    build_settings_api_view,
    build_settings_channels_view,
    build_settings_slots_view,
    build_settings_toggles_view,
    build_settings_view,
)

logger = logging.getLogger(__name__)

TOGGLE_LABELS = {
    "auto_assign_slot": "انتساب خودکار اسلات",
    "auto_format": "ویرایش خودکار پست",
    "auto_metadata": "استخراج خودکار متادیتا",
}


def _normalize_slot(raw: str) -> str:
    from ..database.settings import _normalize_slot as _slot

    return _slot(raw)


async def _precheck_chat(context: ContextTypes.DEFAULT_TYPE, target):
    """بررسی دسترسی ربات به کانال و ادمین بودنش. خروجی: (chat, خطا)."""
    try:
        chat = await context.bot.get_chat(target)
    except TelegramError:
        return None, Msg.SETTINGS_CHANNEL_CHECK_FAILED

    if chat.type not in ("channel", "supergroup", "group"):
        return None, Msg.SETTINGS_CHANNEL_INVALID

    try:
        member = await context.bot.get_chat_member(chat.id, context.bot.id)
    except TelegramError:
        return None, Msg.SETTINGS_CHANNEL_CHECK_FAILED

    if member.status not in ("administrator", "creator"):
        return None, Msg.SETTINGS_CHANNEL_BOT_NOT_ADMIN

    return chat, None


async def _send_prompt(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    text: str,
) -> None:
    from telegram import InlineKeyboardMarkup

    await context.bot.send_message(
        chat_id=chat_id,
        text=text,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            [[ib("❌ انصراف", callback_data="flow:cancel", style="danger")]]
        ),
    )


# ---------------------------------------------------------------------------
#  هندلر دکمه‌های تنظیمات
# ---------------------------------------------------------------------------
async def settings_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    query = update.callback_query
    if query is None:
        return

    user = update.effective_user
    if not config.is_owner(user.id if user else None):
        try:
            await query.answer(Msg.OWNER_ONLY, show_alert=True)
        except Exception:  # noqa: BLE001
            pass
        return

    data = query.data or ""
    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else ""
    chat_id = update.effective_chat.id
    context.user_data.pop("flow", None)

    async def answer(text: Optional[str] = None, alert: bool = False) -> None:
        try:
            await query.answer(text, show_alert=alert)
        except Exception:  # noqa: BLE001
            pass

    async def show(builder) -> None:
        text, markup = builder()
        await render_panel(context, chat_id, text, markup)

    try:
        # بستن تنظیمات
        if action == "close":
            await answer()
            from ..services.pv import close_panel

            await close_panel(context, chat_id)
            await context.bot.send_message(
                chat_id=chat_id,
                text=Msg.SETTINGS_CLOSED,
            )
            return

        # صفحهٔ اصلی تنظیمات
        if action == "panel":
            await answer()
            await show(build_settings_view)
            return

        # ادمین‌ها
        if action == "admins":
            await answer()
            await show(build_settings_admins_view)
            return

        if action == "adm_add":
            await answer()
            context.user_data["flow"] = {"kind": "st_admin"}
            await _send_prompt(context, chat_id, Msg.SETTINGS_ADMIN_PROMPT)
            return

        if action == "adm_del" and len(parts) >= 3:
            user_id = int(parts[2])
            removed = db.remove_admin(user_id)
            await answer(
                Msg.SETTINGS_ADMIN_REMOVED if removed else "ℹ️ این ادمین پیدا نشد.",
                alert=not removed,
            )
            await show(build_settings_admins_view)
            return

        # کانال‌ها
        if action == "channels":
            await answer()
            await show(build_settings_channels_view)
            return

        if action == "ch_set" and len(parts) >= 3:
            role = parts[2]
            await answer()
            context.user_data["flow"] = {"kind": "st_channel", "role": role}
            await _send_prompt(context, chat_id, Msg.SETTINGS_CHANNEL_PROMPT)
            return

        if action == "ch_del" and len(parts) >= 3:
            role = parts[2]
            db.remove_channel(role)
            await answer(Msg.SETTINGS_CHANNEL_REMOVED.format(role=role))
            await show(build_settings_channels_view)
            return

        # تاگل‌ها
        if action == "toggles":
            await answer()
            await show(build_settings_toggles_view)
            return

        if action == "tg" and len(parts) >= 3:
            key = parts[2]
            if key == "auto_assign_slot":
                db.set_setting("auto_assign_slot", not config.AUTO_ASSIGN_SLOT)
            elif key == "auto_format":
                db.set_setting("auto_format", not config.AUTO_FORMAT)
            elif key == "auto_metadata":
                db.set_setting("auto_metadata", not config.AUTO_METADATA)
            else:
                await answer()
                return
            current = {
                "auto_assign_slot": config.AUTO_ASSIGN_SLOT,
                "auto_format": config.AUTO_FORMAT,
                "auto_metadata": config.AUTO_METADATA,
            }[key]
            await answer(
                Msg.SETTINGS_TOGGLED.format(
                    label=TOGGLE_LABELS.get(key, key),
                    state="روشن" if current else "خاموش",
                )
            )
            await show(build_settings_toggles_view)
            return

        # اسلات‌ها
        if action == "slots":
            await answer()
            await show(build_settings_slots_view)
            return

        if action == "slots_edit":
            await answer()
            context.user_data["flow"] = {"kind": "st_slots"}
            await _send_prompt(context, chat_id, Msg.SETTINGS_SLOTS_PROMPT)
            return

        # API
        if action == "api":
            await answer()
            await show(build_settings_api_view)
            return

        if action == "api_token":
            raw, info = create_token(db, label="panel")
            await answer("🔑 توکن ساخته شد")
            await context.bot.send_message(
                chat_id=chat_id,
                text=(
                    "🔑 <b>توکن تازهٔ API</b>\n"
                    f"<code>{raw}</code>\n\n"
                    "این توکن فقط همین یک‌بار نمایش داده می‌شود؛ جای امن ذخیره‌اش کن.\n"
                    f"شناسه: <code>{info['id']}</code>"
                ),
                parse_mode="HTML",
            )
            await show(build_settings_api_view)
            return

        # بکاپ
        if action == "backup":
            await answer()
            await _send_backup(context, chat_id)
            await show(build_settings_view)
            return

        await answer()
    except Exception:  # noqa: BLE001
        logger.exception("خطا در هندلر تنظیمات (%s)", data)
        await answer("❌ خطایی رخ داد.", alert=True)


async def _send_backup(context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:
    db_path = config.DB_PATH
    if not os.path.isfile(db_path):
        await context.bot.send_message(
            chat_id=chat_id, text=Msg.BACKUP_FAILED.format(error="فایل دیتابیس پیدا نشد.")
        )
        return

    buffer = io.BytesIO()
    try:
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(db_path, arcname="popflow.db")
    except Exception as exc:  # noqa: BLE001
        await context.bot.send_message(
            chat_id=chat_id, text=Msg.BACKUP_FAILED.format(error=str(exc))
        )
        return

    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    buffer.seek(0)
    await context.bot.send_document(
        chat_id=chat_id,
        document=buffer,
        filename=f"popflow_backup_{stamp}.zip",
        caption=f"💾 بکاپ POPFlow — {BOT_VERSION}",
    )
    await context.bot.send_message(chat_id=chat_id, text=Msg.BACKUP_SENT)


# ---------------------------------------------------------------------------
#  ورودی‌های متنی تنظیمات
# ---------------------------------------------------------------------------
async def handle_settings_input(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    flow,
    message,
) -> None:
    from telegram import InlineKeyboardMarkup

    chat_id = update.effective_chat.id
    kind = flow.get("kind")

    async def done(text: str, builder) -> None:
        context.user_data.pop("flow", None)
        text_view, markup = builder()
        await render_panel(context, chat_id, text_view, markup)
        await context.bot.send_message(
            chat_id=chat_id,
            text=text,
            reply_markup=InlineKeyboardMarkup(
                [[ib("❌ انصراف", callback_data="flow:cancel", style="danger")]]
            ),
        )

    if kind == "st_admin":
        user_id = forwarded_user_id(message)
        if user_id is None:
            text = normalize_digits((message.text or "").strip())
            user_id = int(text) if text.isdigit() else None

        if not user_id or user_id <= 0:
            await _send_prompt(context, chat_id, Msg.SETTINGS_ADMIN_INVALID)
            return
        if user_id == config.OWNER_ID:
            context.user_data.pop("flow", None)
            await context.bot.send_message(chat_id=chat_id, text=Msg.SETTINGS_ADMIN_IS_OWNER)
            return
        if any(int(a["user_id"]) == int(user_id) for a in db.list_admins()):
            context.user_data.pop("flow", None)
            await context.bot.send_message(chat_id=chat_id, text=Msg.SETTINGS_ADMIN_ALREADY)
            return

        name = ""
        username = ""
        origin = getattr(message, "forward_origin", None)
        if origin is not None:
            sender = getattr(origin, "sender_user", None)
            if sender is not None:
                name = sender.full_name or ""
                username = sender.username or ""

        db.add_admin(
            user_id,
            name=name,
            username=username,
            added_by=update.effective_user.id if update.effective_user else None,
        )
        await done(Msg.SETTINGS_ADMIN_ADDED, build_settings_admins_view)
        return

    if kind == "st_channel":
        role = flow.get("role") or "test"
        target = resolve_chat_target(message)
        if target is None:
            await _send_prompt(context, chat_id, Msg.SETTINGS_CHANNEL_INVALID)
            return

        chat, error = await _precheck_chat(context, target)
        if error is not None:
            await _send_prompt(context, chat_id, error)
            return

        title = getattr(chat, "title", None) or getattr(chat, "username", None) or ""
        username = getattr(chat, "username", None) or ""
        db.set_channel(role, chat.id, title=title, username=username)

        reply_text = Msg.SETTINGS_CHANNEL_SAVED.format(role=role)
        if role == "test":
            ok, panel_message = await send_or_update_panel(context)
            reply_text += "\n" + ("📌 " + panel_message if ok else panel_message)

        await done(reply_text, build_settings_channels_view)
        return

    if kind == "st_slots":
        raw = message.text or ""
        slots = []
        for part in raw.replace("،", ",").split(","):
            normalized = _normalize_slot(part)
            if normalized and normalized not in slots:
                slots.append(normalized)

        if not slots:
            await _send_prompt(context, chat_id, Msg.SETTINGS_SLOTS_INVALID)
            return

        db.set_setting("default_slots", slots)
        await done(Msg.SETTINGS_SLOTS_SAVED, build_settings_slots_view)
        return

    context.user_data.pop("flow", None)