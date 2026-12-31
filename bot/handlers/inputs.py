"""پردازش ورودی‌های متنی ادمین (جریان‌های مرحله‌به‌مرحلهٔ پی‌وی).

به‌جای ConversationHandler از یک «flow» ساده در user_data استفاده شده است:
- هر دکمه‌ای که ورودی متنی می‌خواهد، flow را ست می‌کند و پیام راهنما می‌فرستد.
- پیام متنی بعدی ادمین در پی‌وی توسط همین هندلر پردازش می‌شود.
- دکمه‌های منوی اصلی همیشه flow را پاک می‌کنند (گم‌شدن در flow قدیمی ممکن نیست).
"""

import logging
from typing import Any, Dict, Optional

from telegram import InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from ..config import config
from ..constants import (
    DEFAULT_POPUP_TEXT,
    MAX_BUTTONS,
    MAX_BUTTON_TEXT_LENGTH,
    MAX_COPY_TEXT_LENGTH,
    MAX_POPUP_TEXT_LENGTH,
    MAX_POST_TEXT,
    MEDIA_LINK,
    Msg,
)
from ..database import db
from ..keyboards import ib
from .base import handle_unknown_text
from ..services.buttons import (
    deserialize_buttons,
    next_free_row,
    normalize_button_item,
    normalize_buttons,
    serialize_buttons,
)
from ..services.post_flow import (
    create_post_from_message,
    notify_new_post,
    set_tentative_time,
)
from ..services.pv import clear_flow, render_panel
from ..utils import (
    TEHRAN_TZ,
    entities_dicts,
    entities_from_utf16,
    extract_forward_post_link,
    extract_forwarded_message_target,
    normalize_digits,
    normalize_photo_url,
)
from ..views import (
    build_buttons_view,
    build_button_inspector_view,
    build_image_view,
    build_meta_view,
    build_posts_list_view,
    build_schedule_done_view,
)

logger = logging.getLogger(__name__)

_NUMERIC_META_FIELDS = ("season", "part", "episodes", "release_year", "score")


def _prompt_cancel_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[ib("❌ انصراف", callback_data="flow:cancel", style="danger")]]
    )


async def _send(context: ContextTypes.DEFAULT_TYPE, chat_id: int, text: str) -> None:
    await context.bot.send_message(
        chat_id=chat_id,
        text=text,
        parse_mode="HTML",
        reply_markup=_prompt_cancel_markup(),
    )


def _update_buttons(post_id: int, buttons) -> None:
    db.update_post(post_id, buttons_json=serialize_buttons(buttons))


async def _handle_minute(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    flow: Dict[str, Any],
    text: str,
) -> None:
    normalized = normalize_digits(text.strip())
    if not normalized.isdigit() or not (0 <= int(normalized) <= 59):
        await _send(context, update.effective_chat.id, Msg.SCHED_MINUTE_INVALID)
        return

    minute = int(normalized)
    from datetime import datetime

    from ..services.slots import validate_future_schedule

    year, month, day, hour = (
        int(flow["year"]), int(flow["month"]),
        int(flow["day"]), int(flow["hour"]),
    )
    ok, error = validate_future_schedule(year, month, day, hour, minute)
    if not ok:
        clear_flow(context)
        await _send(context, update.effective_chat.id, error)
        return

    local_dt = datetime(year, month, day, hour, minute, tzinfo=TEHRAN_TZ)
    clash = db.post_at_slot(
        local_dt.strftime("%Y-%m-%d"),
        local_dt.strftime("%H:%M"),
        exclude_post_id=int(flow["post_id"]),
    )
    if clash:
        await _send(
            context,
            update.effective_chat.id,
            Msg.SCHED_SLOT_TAKEN.format(code=clash.get("code") or "—"),
        )
        return

    await set_tentative_time(context, int(flow["post_id"]), local_dt)
    clear_flow(context)

    post = db.get_post(int(flow["post_id"]))
    if post:
        text_view, markup = build_schedule_done_view(post)
        await render_panel(
            context, update.effective_chat.id, text_view, markup
        )
    await _send(context, update.effective_chat.id, Msg.POST_CODE_SET)


async def _handle_btn_text(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    flow: Dict[str, Any],
    text: str,
) -> None:
    value = " ".join(text.split())
    if not value or len(value) > MAX_BUTTON_TEXT_LENGTH:
        await _send(
            context,
            update.effective_chat.id,
            Msg.BTN_TEXT_INVALID.format(max=MAX_BUTTON_TEXT_LENGTH),
        )
        return

    post_id = int(flow["post_id"])
    post = db.get_post(post_id)
    if not post:
        clear_flow(context)
        await _send(context, update.effective_chat.id, Msg.POST_DETAIL_NOT_FOUND)
        return

    buttons = normalize_buttons(deserialize_buttons(post.get("buttons_json")))
    index = flow.get("index")

    if index is None:
        # دکمهٔ تازه: فعلاً متن را نگه می‌داریم و مقدار (لینک/پاپ‌آپ/کپی) را می‌پرسیم
        btn_type = flow.get("btn_type") or "url"
        context.user_data["flow"] = {
            "kind": "btn_value",
            "post_id": post_id,
            "index": None,
            "btn_type": btn_type,
            "text": value,
        }
        if btn_type == "url":
            prompt = Msg.BTN_URL_PROMPT.format(label=value)
        elif btn_type == "popup":
            prompt = Msg.BTN_POPUP_PROMPT.format(label=value, max=MAX_POPUP_TEXT_LENGTH)
        else:
            prompt = Msg.BTN_COPY_PROMPT.format(label=value, max=MAX_COPY_TEXT_LENGTH)
        await _send(context, update.effective_chat.id, prompt)
        return

    if not (0 <= index < len(buttons)):
        clear_flow(context)
        await _send(context, update.effective_chat.id, "❌ دکمه پیدا نشد.")
        return

    buttons[index]["text"] = value
    _update_buttons(post_id, buttons)
    clear_flow(context)

    post = db.get_post(post_id)
    if post:
        text_view, markup = build_button_inspector_view(post, index)
        await render_panel(context, update.effective_chat.id, text_view, markup)
    await _send(context, update.effective_chat.id, Msg.BTN_SAVED)


async def _handle_btn_value(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    flow: Dict[str, Any],
    message,
    text: str,
) -> None:
    post_id = int(flow["post_id"])
    post = db.get_post(post_id)
    if not post:
        clear_flow(context)
        await _send(context, update.effective_chat.id, Msg.POST_DETAIL_NOT_FOUND)
        return

    btn_type = flow.get("btn_type")
    index = flow.get("index")

    if index is None:
        buttons = normalize_buttons(deserialize_buttons(post.get("buttons_json")))
        if len(buttons) >= MAX_BUTTONS:
            clear_flow(context)
            await _send(
                context,
                update.effective_chat.id,
                Msg.BTN_LIMIT_REACHED.format(max=MAX_BUTTONS),
            )
            return
        btn_type = flow.get("btn_type") or "url"
        label = flow.get("text") or ""
    else:
        buttons = normalize_buttons(deserialize_buttons(post.get("buttons_json")))
        if not (0 <= index < len(buttons)):
            clear_flow(context)
            await _send(context, update.effective_chat.id, "❌ دکمه پیدا نشد.")
            return
        btn_type = buttons[index].get("type", "url")
        label = buttons[index].get("text", "")

    raw = text.strip()

    if btn_type == "url":
        url, reason = normalize_photo_url(raw)
        if reason == "private":
            clear_flow(context)
            await _send(context, update.effective_chat.id, Msg.IMG_LINK_PRIVATE)
            return
        if not url:
            await _send(context, update.effective_chat.id, Msg.BTN_URL_INVALID)
            return
        item = {
            "text": label,
            "type": "url",
            "style": None,
            "row": next_free_row(buttons) if index is None else buttons[index]["row"],
            "url": url,
        }
    elif btn_type == "popup":
        if raw in ("-", "—"):
            popup_text = DEFAULT_POPUP_TEXT
        else:
            popup_text = " ".join(raw.split())
            if not popup_text or len(popup_text) > MAX_POPUP_TEXT_LENGTH:
                await _send(
                    context,
                    update.effective_chat.id,
                    Msg.BTN_POPUP_INVALID.format(max=MAX_POPUP_TEXT_LENGTH),
                )
                return
        item = {
            "text": label,
            "type": "popup",
            "style": None,
            "row": next_free_row(buttons) if index is None else buttons[index]["row"],
            "popup_text": popup_text,
        }
    else:
        copy_text = " ".join(raw.split())
        if not copy_text or len(copy_text) > MAX_COPY_TEXT_LENGTH:
            await _send(
                context,
                update.effective_chat.id,
                Msg.BTN_COPY_INVALID.format(max=MAX_COPY_TEXT_LENGTH),
            )
            return
        item = {
            "text": label,
            "type": "copy",
            "style": None,
            "row": next_free_row(buttons) if index is None else buttons[index]["row"],
            "copy_text": copy_text,
        }

    normalized_item = normalize_button_item(item)
    if normalized_item is None:
        await _send(context, update.effective_chat.id, Msg.BTN_URL_INVALID)
        return

    if index is None:
        buttons.append(normalized_item)
    else:
        old = buttons[index]
        normalized_item["style"] = old.get("style")
        buttons[index] = normalized_item

    _update_buttons(post_id, buttons)
    clear_flow(context)

    post = db.get_post(post_id)
    if post:
        text_view, markup = build_buttons_view(post)
        await render_panel(context, update.effective_chat.id, text_view, markup)
    await _send(context, update.effective_chat.id, Msg.BTN_SAVED)


async def _handle_image_link(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    flow: Dict[str, Any],
    message,
) -> None:
    post_id = int(flow["post_id"])

    link: Optional[str] = None
    reason = ""

    # پیام فورواردی از کانال عمومی؟
    if getattr(message, "forward_origin", None) is not None or getattr(
        message, "forward_from_chat", None
    ) is not None:
        link, reason = extract_forward_post_link(message)
        if reason == "private_channel":
            clear_flow(context)
            await _send(context, update.effective_chat.id, Msg.IMG_LINK_PRIVATE)
            return
        if not link:
            clear_flow(context)
            await _send(context, update.effective_chat.id, Msg.IMG_LINK_INVALID)
            return
    else:
        link, reason = normalize_photo_url(message.text)
        if reason == "private":
            clear_flow(context)
            await _send(context, update.effective_chat.id, Msg.IMG_LINK_PRIVATE)
            return
        if not link:
            await _send(context, update.effective_chat.id, Msg.IMG_LINK_INVALID)
            return

    db.update_post(post_id, photo_url=link, media_type=MEDIA_LINK)
    clear_flow(context)

    post = db.get_post(post_id)
    if post:
        text_view, markup = build_image_view(post)
        await render_panel(context, update.effective_chat.id, text_view, markup)
    await _send(context, update.effective_chat.id, Msg.IMG_SAVED)


async def _handle_meta_edit(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    flow: Dict[str, Any],
    text: str,
) -> None:
    post_id = int(flow["post_id"])
    field = flow.get("field") or ""
    value = text.strip()
    if field in _NUMERIC_META_FIELDS:
        value = normalize_digits(value)
    if field == "release_year":
        import re

        match = re.search(r"(19|20)\d{2}", value)
        value = match.group(0) if match else ""

    db.update_post(post_id, meta_status="edited", **{field: value})
    clear_flow(context)

    post = db.get_post(post_id)
    if post:
        text_view, markup = build_meta_view(post, edit_mode=True)
        await render_panel(context, update.effective_chat.id, text_view, markup)
    await _send(context, update.effective_chat.id, Msg.META_UPDATED)


async def _handle_manual_post(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    message,
) -> None:
    chat_id = update.effective_chat.id
    created_by = update.effective_user.id if update.effective_user else 0

    # حالت اول: فوروارد پیام از چنل تست → همان پیام مرجع انتشار می‌شود
    origin_chat, origin_msg = extract_forwarded_message_target(message)
    test_chat_id = 0
    if origin_chat and origin_msg and origin_chat == db.channel_chat_id("test"):
        test_chat_id = origin_chat

    # متن بدون strip نگه داشته می‌شود تا آفست‌های entityها جابه‌جا نشوند
    text = message.text or message.caption or ""
    entities = entities_from_utf16(
        text,
        entities_dicts(
            message.entities if message.text else message.caption_entities
        ),
    )

    if not text.strip() and not test_chat_id:
        await _send(context, chat_id, "❌ متن پیام خالی است.")
        return

    if len(text) > MAX_POST_TEXT:
        clear_flow(context)
        await _send(context, chat_id, Msg.MANUAL_TEXT_TOO_LONG)
        return

    has_photo = bool(getattr(message, "photo", None))
    photo_file_id = ""
    if has_photo:
        try:
            photo_file_id = message.photo[-1].file_id
        except Exception:  # noqa: BLE001
            photo_file_id = ""

    post_id = create_post_from_message(
        context,
        chat_id=test_chat_id,
        message_id=origin_msg if test_chat_id else 0,
        text=text,
        entities=entities,
        has_photo=has_photo,
        photo_file_id=photo_file_id,
        created_by=created_by,
    )
    clear_flow(context)

    post = db.get_post(post_id)
    if post:
        await notify_new_post(context, post)

    # بازگشت به لیست پست‌ها
    posts = db.list_posts("all", 0, config.PAGE_SIZE)
    total = db.count_posts("all")
    text_view, markup = build_posts_list_view(posts, 0, total, "all")
    await render_panel(context, chat_id, text_view, markup)
    await _send(context, chat_id, Msg.MANUAL_SAVED)


# ---------------------------------------------------------------------------
#  هندلر ورودی متن
# ---------------------------------------------------------------------------
async def handle_text_input(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    message = update.effective_message
    if message is None:
        return

    flow = context.user_data.get("flow")
    if not flow:
        # متن بی‌ربط در پی‌وی: فقط منوی اصلی را نشان بده (مثل ربات آپلودر)
        await handle_unknown_text(update, context)
        return

    kind = flow.get("kind")
    text = (message.text or "").strip()

    if kind == "minute":
        await _handle_minute(update, context, flow, text)
        return

    if kind == "btn_text":
        await _handle_btn_text(update, context, flow, text)
        return

    if kind == "btn_value":
        await _handle_btn_value(update, context, flow, message, text)
        return

    if kind == "image_link":
        await _handle_image_link(update, context, flow, message)
        return

    if kind == "meta_edit":
        await _handle_meta_edit(update, context, flow, text)
        return

    if kind == "manual_post":
        await _handle_manual_post(update, context, message)
        return

    if kind in ("st_admin", "st_channel", "st_slots"):
        from .settings import handle_settings_input

        await handle_settings_input(update, context, flow, message)
        return

    # جریان ناشناس: پاک کن
    clear_flow(context)