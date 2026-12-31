"""تشخیص پست در چنل تست → ویرایش خودکار → نقطهٔ شناسه → اطلاع‌رسانی در پی‌وی."""

import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from telegram import InlineKeyboardMarkup, Update
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

from ..config import config
from ..constants import Msg, STATUS_CONFIRMED
from ..database import db
from ..keyboards import ib
from ..utils import (
    build_post_code,
    dicts_to_entities,
    entities_dicts,
    entities_from_utf16,
    entities_to_utf16,
    fmt_tehran,
    merge_entities,
    now_tehran,
    tehran_to_utc_iso,
)
from ..views import build_new_post_view
from .channel_panel import schedule_refresh
from .fields import build_formatted_text, needs_formatting
from .md_clean import strip_markdown
from .notify import notify_admins
from .post_parse import extract_metadata, has_any_metadata, looks_like_post
from .slots import find_free_slot

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
#  کمکی‌ها
# ---------------------------------------------------------------------------
def is_test_chat(chat: Any) -> bool:
    """آیا این چت همان چنل تست است؟ (آیدی عددی یا username)"""
    if chat is None:
        return False

    target = db.channel_target("test")
    if not target:
        return False

    chat_id = getattr(chat, "id", None)
    username = getattr(chat, "username", None)

    if isinstance(target, int):
        return chat_id == target

    return bool(username) and str(target).lstrip("@").lower() == username.lower()


def _message_text_and_entities(message: Any) -> Tuple[str, List[Dict[str, Any]]]:
    """متن پیام + entityها با ایندکس پایتون (تبدیل از UTF-16 تلگرام)."""
    if getattr(message, "text", None):
        text = message.text
        return text, entities_from_utf16(text, entities_dicts(message.entities))
    caption = getattr(message, "caption", None) or ""
    return caption, entities_from_utf16(
        caption, entities_dicts(getattr(message, "caption_entities", None))
    )


def _message_photo(message: Any) -> Tuple[bool, str]:
    photos = getattr(message, "photo", None)
    if not photos:
        return False, ""
    try:
        return True, photos[-1].file_id
    except Exception:  # noqa: BLE001
        return False, ""


def clean_post_text(
    text: str,
    entities: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[str, List[Dict[str, Any]]]:
    """مارکداون خام را به entity تبدیل و از متن حذف می‌کند (اگر وجود داشت)."""
    clean_text, md_entities = strip_markdown(text)
    if clean_text == text and not md_entities:
        return text, list(entities or [])
    merged = merge_entities([dict(e) for e in (entities or [])], md_entities)
    return clean_text, merged


def create_post_from_message(
    context: ContextTypes.DEFAULT_TYPE,
    *,
    chat_id: int,
    message_id: int,
    text: str,
    entities: Optional[List[Dict[str, Any]]] = None,
    has_photo: bool = False,
    photo_file_id: str = "",
    created_by: int = 0,
) -> int:
    meta = extract_metadata(text)
    entities_json = json.dumps(entities or [], ensure_ascii=False)

    post_id = db.create_post(
        test_chat_id=chat_id,
        test_msg_id=message_id,
        text=text,
        entities_json=entities_json,
        has_photo=has_photo,
        photo_file_id=photo_file_id,
        created_by=created_by,
        anime_name=meta["anime_name"],
        season=meta["season"],
        part=meta["part"],
        episodes=meta["episodes"],
        summary=meta["summary"],
        score=meta["score"],
        genres=meta["genres"],
        age_rating=meta["age_rating"],
        release_year=meta["release_year"],
        release_season=meta["release_season"],
        studio=meta["studio"],
    )
    return post_id


# ---------------------------------------------------------------------------
#  ویرایش خودکار پست در چنل تست
# ---------------------------------------------------------------------------
async def apply_auto_format(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    message_id: int,
    text: str,
    entities: List[Dict[str, Any]],
) -> Optional[str]:
    """بولد/نقل‌قول خودکار را اعمال می‌کند.

    خروجی: متن نهاییِ پست اگر ویرایشی انجام شد، وگرنه None.
    متن نهایی ممکن است با متن ورودی فرق داشته باشد چون مارکداون خام
    (مثل «**سال انتشار: 2026**») هم تمیز می‌شود.
    """
    if not config.AUTO_FORMAT:
        return None
    if not needs_formatting(text, entities):
        return None

    final_text, new_entities = build_formatted_text(text, entities)
    try:
        await context.bot.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text=final_text,
            # آفست‌های تلگرام UTF-16 است؛ entityهای داخلی ایندکس پایتون دارند
            entities=dicts_to_entities(entities_to_utf16(final_text, new_entities)),
        )
    except BadRequest as exc:
        if "not modified" in str(exc).lower():
            return None
        logger.warning("ویرایش خودکار پست %s ناموفق بود: %s", message_id, exc)
        await notify_admins(context.bot, Msg.FORMAT_FAILED.format(error=str(exc)))
        return None
    except TelegramError as exc:
        logger.warning("ویرایش خودکار پست %s ناموفق بود: %s", message_id, exc)
        await notify_admins(context.bot, Msg.FORMAT_FAILED.format(error=str(exc)))
        return None

    logger.info(
        "قالب‌بندی خودکار پست %s اعمال شد (%d entity، متن %d نویسه)",
        message_id,
        len(new_entities),
        len(final_text),
    )
    return final_text


# ---------------------------------------------------------------------------
#  نقطهٔ شناسه در چنل تست
# ---------------------------------------------------------------------------
async def send_dot_message(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    reply_to: Optional[int] = None,
) -> Optional[int]:
    try:
        sent = await context.bot.send_message(
            chat_id=chat_id, text="•", reply_to_message_id=reply_to
        )
    except Exception:  # noqa: BLE001 — ریپلای در بعضی چنل‌ها مجاز نیست
        try:
            sent = await context.bot.send_message(chat_id=chat_id, text="•")
        except TelegramError as exc:
            logger.warning("ارسال نقطهٔ پست در چنل تست ناموفق بود: %s", exc)
            return None

    db.remember_bot_message(int(chat_id), int(sent.message_id), "dot")
    return int(sent.message_id)


async def update_dot_code(
    context: ContextTypes.DEFAULT_TYPE,
    post_id: int,
) -> None:
    post = db.get_post(post_id)
    if not post:
        return

    dot_id = int(post.get("dot_msg_id") or 0)
    if not dot_id:
        return

    chat_id = int(post.get("test_chat_id") or 0) or db.channel_chat_id("test")
    if not chat_id:
        return

    text = (post.get("code") or "•").strip() or "•"
    try:
        await context.bot.edit_message_text(
            chat_id=chat_id, message_id=dot_id, text=text
        )
    except BadRequest as exc:
        if "not modified" in str(exc).lower():
            return
        logger.warning("ویرایش نقطهٔ پست %s ناموفق بود: %s", post_id, exc)
    except TelegramError as exc:
        logger.warning("ویرایش نقطهٔ پست %s ناموفق بود: %s", post_id, exc)


# ---------------------------------------------------------------------------
#  زمان موقت
# ---------------------------------------------------------------------------
def _unique_code(base_code: str, exclude_post_id: int) -> str:
    code = base_code
    counter = 2
    while db.post_code_exists(code, exclude_post_id=exclude_post_id):
        code = f"{base_code}-{counter}"
        counter += 1
    return code


async def set_tentative_time(
    context: ContextTypes.DEFAULT_TYPE,
    post_id: int,
    local_dt: datetime,
    *,
    update_dot: bool = True,
) -> str:
    """زمان موقت را ثبت می‌کند و کد شناسه را برمی‌گرداند."""
    utc_iso = tehran_to_utc_iso(
        local_dt.year, local_dt.month, local_dt.day,
        local_dt.hour, local_dt.minute,
    )
    slot_date = local_dt.strftime("%Y-%m-%d")
    slot_time = local_dt.strftime("%H:%M")
    code = _unique_code(build_post_code(local_dt), exclude_post_id=post_id)

    db.set_tentative(post_id, utc_iso, slot_date, slot_time, code)

    if update_dot:
        await update_dot_code(context, post_id)
    schedule_refresh(context.bot)
    return code


async def clear_tentative_time(
    context: ContextTypes.DEFAULT_TYPE,
    post_id: int,
) -> None:
    """زمان‌بندی پست را پاک می‌کند و نقطهٔ زیر پست را به «•» برمی‌گرداند."""
    db.clear_tentative(int(post_id))
    post = db.get_post(int(post_id))
    if post and post.get("dot_msg_id"):
        dot_id = int(post["dot_msg_id"])
        chat_id = int(post.get("test_chat_id") or 0) or db.channel_chat_id("test")
        if chat_id:
            try:
                await context.bot.edit_message_text(
                    chat_id=chat_id, message_id=dot_id, text="•"
                )
            except BadRequest as exc:
                if "not modified" not in str(exc).lower():
                    logger.debug("بازگرداندن نقطه ناموفق بود: %s", exc)
            except TelegramError as exc:
                logger.debug("بازگرداندن نقطه ناموفق بود: %s", exc)
    schedule_refresh(context.bot)


# ---------------------------------------------------------------------------
#  اطلاع‌رسانی در پی‌وی
# ---------------------------------------------------------------------------
def next_free_slot_hint() -> str:
    """متن پیشنهادی نزدیک‌ترین اسلات آزاد (برای یادآوری به ادمین)."""
    slot = find_free_slot(
        config.DEFAULT_SLOTS,
        now_tehran(),
        lambda date_key: set(db.occupied_slot_times(date_key)),
    )
    if slot is None:
        return ""
    return fmt_tehran(
        tehran_to_utc_iso(slot.year, slot.month, slot.day, slot.hour, slot.minute),
        with_gregorian=True,
    )


async def notify_new_post(
    context: ContextTypes.DEFAULT_TYPE,
    post: Dict[str, Any],
) -> None:
    hint = ""
    if not post.get("tentative_at"):
        hint = next_free_slot_hint()
    text, markup = build_new_post_view(post, free_slot_hint=hint)
    await notify_admins(context.bot, text, reply_markup=markup)


# ---------------------------------------------------------------------------
#  هندلرهای چنل تست
# ---------------------------------------------------------------------------
async def handle_channel_post(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    message = update.effective_message
    chat = update.effective_chat
    if message is None or chat is None:
        return
    if not is_test_chat(chat):
        return

    chat_id = int(chat.id)
    message_id = int(message.message_id)

    # پیام‌های خود ربات (نقطه، پنل، ...)
    if db.is_bot_message(chat_id, message_id):
        return

    # از قبل ثبت شده؟
    if db.get_post_by_test_message(chat_id, message_id):
        return

    text, entities = _message_text_and_entities(message)
    if not text.strip():
        return

    # پیام غیرپستی: فقط در inbox ذخیره و به ادمین اطلاع داده می‌شود
    if not looks_like_post(text):
        db.save_inbox(chat_id, message_id, text, json.dumps(entities, ensure_ascii=False))
        markup = InlineKeyboardMarkup(
            [
                [
                    ib(
                        "➕ ثبت به‌عنوان پست",
                        callback_data=f"np_reg:{chat_id}:{message_id}",
                    )
                ]
            ]
        )
        await notify_admins(
            context.bot, Msg.NON_POST_NOTICE, reply_markup=markup
        )
        return

    # مارکداون خام (اگر پست بدون parse_mode آمده باشد) قبل از ثبت تمیز می‌شود
    text, entities = clean_post_text(text, entities)

    has_photo, photo_file_id = _message_photo(message)
    created_by = update.effective_user.id if update.effective_user else 0

    post_id = create_post_from_message(
        context,
        chat_id=chat_id,
        message_id=message_id,
        text=text,
        entities=entities,
        has_photo=has_photo,
        photo_file_id=photo_file_id,
        created_by=created_by,
    )

    # ۱) ویرایش خودکار متن پست (بولد/نقل‌قول)
    await apply_auto_format(context, chat_id, message_id, text, entities)
    _, final_entities = build_formatted_text(text, entities)
    db.update_post(
        post_id,
        entities_json=json.dumps(final_entities, ensure_ascii=False),
    )

    # ۲) نقطهٔ بعد از پست
    dot_id = await send_dot_message(context, chat_id, reply_to=message_id)
    if dot_id:
        db.update_post(post_id, dot_msg_id=dot_id)

    # ۳) هیچ زمان‌بندی خودکاری انجام نمی‌شود: نقطهٔ زیر پست تا وقتی ادمین
    #    خودش در پی‌وی «زمان‌بندی موقت» را ثبت نکرده، همان «•» می‌ماند و
    #    بعد از ثبت، به شناسهٔ `#P...` تبدیل می‌شود.
    schedule_refresh(context.bot)

    # ۴) اطلاع‌رسانی در پی‌وی ادمین‌ها
    post = db.get_post(post_id)
    if post:
        await notify_new_post(context, post)


async def handle_channel_edit(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    message = update.edited_channel_post
    if message is None:
        return

    chat = message.chat
    if chat is None or not is_test_chat(chat):
        return

    chat_id = int(chat.id)
    if db.is_bot_message(chat_id, int(message.message_id)):
        return

    post = db.get_post_by_test_message(chat_id, int(message.message_id))
    if not post:
        return

    text, entities = _message_text_and_entities(message)
    if not text.strip():
        return

    text, entities = clean_post_text(text, entities)
    text_changed = (post.get("text") or "").strip() != text.strip()

    db.update_post(
        post["id"],
        text=text,
        entities_json=json.dumps(entities, ensure_ascii=False),
    )

    # اگر پست تأییدشده بود و متنش عوض شده، «تأیید نهایی» باطل می‌شود
    # تا چیزی که منتشر می‌شود دقیقاً همان چیزی باشد که ادمین دیده و تأیید کرده.
    if text_changed and post.get("status") == STATUS_CONFIRMED:
        db.set_tentative(
            post["id"],
            post.get("tentative_at") or "",
            post.get("slot_date") or "",
            post.get("slot_time") or "",
            post.get("code") or "",
        )
        await notify_admins(context.bot, Msg.POST_EDITED_AFTER_CONFIRM)
        schedule_refresh(context.bot)
        return

    # اگر ادمین متن را دوباره ویرایش کرده باشد، متادیتا را از نو استخراج کن
    # (اما اگر ادمین قبلاً در پی‌وی متادیتا را ویرایش/تأیید/رد کرده باشد،
    #  دست‌نخورده می‌ماند تا تغییراتش بازنویسی نشود)
    if (post.get("meta_status") or "") in ("", "new"):
        meta = extract_metadata(text)
        if has_any_metadata(meta):
            db.update_post(post["id"], **meta)

    # ویرایش خودکار (idempotent — اگر قبلاً اعمال شده باشد کاری نمی‌کند)
    await apply_auto_format(context, chat_id, int(message.message_id), text, entities)
    _, final_entities = build_formatted_text(text, entities)
    db.update_post(
        post["id"],
        entities_json=json.dumps(final_entities, ensure_ascii=False),
    )
    schedule_refresh(context.bot)