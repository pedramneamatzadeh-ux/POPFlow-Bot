"""پردازش ورودی‌های متنی ادمین (جریان‌های مرحله‌به‌مرحلهٔ پی‌وی).

به‌جای ConversationHandler از یک «flow» ساده در user_data استفاده شده است:
- هر دکمه‌ای که ورودی متنی می‌خواهد، flow را ست می‌کند و پیام راهنما می‌فرستد.
- پیام متنی بعدی ادمین در پی‌وی توسط همین هندلر پردازش می‌شود.
- دکمه‌های منوی اصلی همیشه flow را پاک می‌کنند (گم‌شدن در flow قدیمی ممکن نیست).
"""

import logging
from typing import Any, Dict, Optional

from telegram import InlineKeyboardMarkup, Update
from telegram.error import BadRequest, TelegramError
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
    MEDIA_PHOTO,
    Msg,
)
from ..database import db
from ..keyboards import ib
from .base import handle_unknown_text
from ..services.buttons import (
    deserialize_buttons,
    find_index_by_uid,
    next_free_row,
    normalize_button_item,
    normalize_buttons,
    serialize_buttons,
)
from ..services.post_flow import (
    create_post_from_message,
    notify_new_post,
)
from ..services.pv import PV_PANEL_KEY, clear_flow, render_panel
from ..services.sched import get_draft, set_draft
from ..utils import (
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
)

logger = logging.getLogger(__name__)

_NUMERIC_META_FIELDS = ("season", "part", "episodes", "release_year", "score")


def _prompt_cancel_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[ib("❌ انصراف", callback_data="flow:cancel", style="danger")]]
    )


async def _send(context: ContextTypes.DEFAULT_TYPE, chat_id: int, text: str) -> None:
    """پیام خطا/راهنما را داخل همان پیام پنل نشان می‌دهد (نه پیام تازه)."""
    markup = _prompt_cancel_markup()
    panel_id = context.user_data.get(PV_PANEL_KEY)
    if panel_id:
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=int(panel_id),
                text=text,
                parse_mode="HTML",
                reply_markup=markup,
            )
            return
        except BadRequest as exc:
            if "not modified" in str(exc).lower():
                return
            logger.debug("ویرایش پیام پنل ناموفق بود: %s", exc)
        except TelegramError as exc:
            logger.debug("ویرایش پیام پنل ناموفق بود: %s", exc)

    await context.bot.send_message(
        chat_id=chat_id,
        text=text,
        parse_mode="HTML",
        reply_markup=markup,
    )


async def _discard_input(update: Update) -> None:
    """پیام ورودی ادمین (متن/عکسی که برای جریان فرستاده) را پاک می‌کند.

    پنل همیشه در همان پیام قبلی ویرایش می‌شود، پس ورودی ادمین دیگر لازم نیست
    و فقط پی‌وی را شلوغ می‌کند. خطا نادیده گرفته می‌شود (مثلاً پیام قدیمی).
    """
    message = update.effective_message
    if message is None:
        return
    try:
        await message.delete()
    except (BadRequest, TelegramError):
        logger.debug("حذف پیام ورودی ناموفق بود", exc_info=True)


def _flow_button_index(post: Dict[str, Any], flow: Dict[str, Any]) -> Optional[int]:
    """اندیس دکمهٔ جریان را با شناسهٔ پایدار (uid) پیدا می‌کند تا بعد از جابه‌جایی
    دکمهٔ اشتباه ویرایش نشود."""
    index = flow.get("index")
    uid = flow.get("uid")
    if uid:
        buttons = normalize_buttons(deserialize_buttons(post.get("buttons_json")))
        found = find_index_by_uid(buttons, str(uid))
        if found >= 0:
            return found
    return index if isinstance(index, int) else None


def _update_buttons(post_id: int, buttons) -> None:
    db.update_post(post_id, buttons_json=serialize_buttons(buttons))


async def _render_schedule_panel(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    post_id: int,
    message: str = "",
) -> None:
    from ..views import build_schedule_panel_view

    post = db.get_post(int(post_id))
    if not post:
        return
    draft = get_draft(context, int(post_id))
    text, markup = build_schedule_panel_view(
        post, draft, existing_iso=post.get("tentative_at") or "", message=message
    )
    await render_panel(context, chat_id, text, markup)


async def _handle_sched_day(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    flow: Dict[str, Any],
    text: str,
) -> None:
    post_id = int(flow["post_id"])
    draft = get_draft(context, post_id)
    raw = normalize_digits(text.strip())
    from ..services.sched import days_in_month

    max_days = days_in_month(draft["year"], draft["month"])
    if not raw.isdigit() or not (1 <= int(raw) <= max_days):
        await _send(
            context,
            update.effective_chat.id,
            f"❌ روز نامعتبر است؛ عددی بین ۱ تا {max_days} بفرست.",
        )
        return

    set_draft(context, post_id, day=int(raw))
    clear_flow(context)
    await _discard_input(update)
    await _render_schedule_panel(context, update.effective_chat.id, post_id)


async def _handle_sched_year(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    flow: Dict[str, Any],
    text: str,
) -> None:
    post_id = int(flow["post_id"])
    raw = normalize_digits(text.strip())
    from ..utils import now_tehran

    min_year = now_tehran().year
    if not raw.isdigit() or not (min_year <= int(raw) <= 2100):
        await _send(
            context,
            update.effective_chat.id,
            f"❌ سال نامعتبر است؛ عددی بین {min_year} تا 2100 بفرست.",
        )
        return

    set_draft(context, post_id, year=int(raw))
    clear_flow(context)
    await _discard_input(update)
    await _render_schedule_panel(context, update.effective_chat.id, post_id)


async def _handle_sched_minute(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    flow: Dict[str, Any],
    text: str,
) -> None:
    post_id = int(flow["post_id"])
    raw = normalize_digits(text.strip())
    if not raw.isdigit() or not (0 <= int(raw) <= 59):
        await _send(context, update.effective_chat.id, Msg.SCHED_MINUTE_INVALID)
        return

    set_draft(context, post_id, minute=int(raw))
    clear_flow(context)
    await _discard_input(update)
    await _render_schedule_panel(context, update.effective_chat.id, post_id)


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
    index = _flow_button_index(post, flow)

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
        await _discard_input(update)
        await _send(context, update.effective_chat.id, prompt)
        return

    if not (0 <= index < len(buttons)):
        clear_flow(context)
        await _send(context, update.effective_chat.id, "❌ دکمه پیدا نشد.")
        return

    buttons[index]["text"] = value
    _update_buttons(post_id, buttons)
    clear_flow(context)
    await _discard_input(update)

    post = db.get_post(post_id)
    if post:
        text_view, markup = build_button_inspector_view(post, index)
        await render_panel(context, update.effective_chat.id, text_view, markup)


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
    index = _flow_button_index(post, flow)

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
    await _discard_input(update)

    post = db.get_post(post_id)
    if post:
        text_view, markup = build_buttons_view(post)
        await render_panel(context, update.effective_chat.id, text_view, markup)


async def _handle_image_photo(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    flow: Dict[str, Any],
) -> None:
    message = update.effective_message
    photos = getattr(message, "photo", None)
    if not photos:
        await _send(context, update.effective_chat.id, Msg.IMG_PHOTO_INVALID)
        return

    post_id = int(flow["post_id"])
    try:
        file_id = photos[-1].file_id
    except (AttributeError, IndexError, TypeError):
        await _send(context, update.effective_chat.id, Msg.IMG_PHOTO_INVALID)
        return

    db.update_post(post_id, media_type=MEDIA_PHOTO, photo_file_id=file_id, photo_url="")
    clear_flow(context)
    await _discard_input(update)
    post = db.get_post(post_id)
    if post:
        text_view, markup = build_image_view(post)
        await render_panel(context, update.effective_chat.id, text_view, markup)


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
    await _discard_input(update)

    post = db.get_post(post_id)
    if post:
        text_view, markup = build_image_view(post)
        await render_panel(context, update.effective_chat.id, text_view, markup)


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
    await _discard_input(update)

    post = db.get_post(post_id)
    if post:
        text_view, markup = build_meta_view(post, edit_mode=True)
        await render_panel(context, update.effective_chat.id, text_view, markup)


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
        # متن بی‌ربط در پی‌وی: نادیده گرفته می‌شود (بدون پیام اضافی)
        await handle_unknown_text(update, context)
        return

    kind = flow.get("kind")
    text = (message.text or "").strip()

    if kind == "sched_day":
        await _handle_sched_day(update, context, flow, text)
        return

    if kind == "sched_year":
        await _handle_sched_year(update, context, flow, text)
        return

    if kind == "sched_minute":
        await _handle_sched_minute(update, context, flow, text)
        return

    if kind == "image_photo":
        await _handle_image_photo(update, context, flow)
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