"""ارسال پست‌ها به چنل اصلی در «آخرین لحظه» — با حفظ کامل فرمت‌دهی و دکمه‌ها.

نکتهٔ کلیدی (درخواست مالک): زمان ثبت‌شده «موقت» است و پست در لحظهٔ انتشار
از روی پیام چنل تست کپی می‌شود؛ یعنی اگر تا آخرین لحظه متن پست در چنل تست
ویرایش شده باشد (بولد، نقل‌قول، لینک و ...) همان نسخهٔ نهایی منتشر می‌شود.
"""

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from telegram import LinkPreviewOptions

from ..constants import (
    MAX_CAPTION,
    MEDIA_COPY,
    MEDIA_LINK,
    MEDIA_NONE,
    MEDIA_PHOTO,
)
from ..utils import dicts_to_entities, entities_to_utf16, json_to_entities, py_index_to_utf16
from .buttons import build_buttons_markup, deserialize_buttons

logger = logging.getLogger(__name__)


@dataclass
class PublishResult:
    ok: bool
    message_id: Optional[int] = None
    error: str = ""
    mode_used: str = ""


def _caption_entities(entities: List[Any], limit: int) -> List[Any]:
    """entityهای داخل محدودهٔ کپشن (با برش انتهای entityهای بلند)."""
    result: List[Any] = []
    for entity in entities or []:
        offset = getattr(entity, "offset", 0)
        length = getattr(entity, "length", 0)
        if offset >= limit:
            continue
        if offset + length > limit:
            length = limit - offset
        if length <= 0:
            continue
        data = entity.to_dict()
        data["length"] = length
        result.append(type(entity).de_json(data, None))
    return result


async def publish_post(
    bot,
    post: Dict[str, Any],
    main_chat,
    buttons: Optional[List[Dict[str, Any]]] = None,
) -> PublishResult:
    """پست را در چنل اصلی منتشر می‌کند و نتیجه را برمی‌گرداند."""
    post_id = int(post.get("id") or 0)
    if buttons is None:
        buttons = deserialize_buttons(post.get("buttons_json"))
    markup = build_buttons_markup(buttons, post_id=post_id)

    text = post.get("text") or ""
    # entityهای دیتابیس ایندکس پایتون دارند؛ برای ارسال به UTF-16 تبدیل می‌شوند
    entities = dicts_to_entities(
        entities_to_utf16(text, json_to_entities(post.get("entities_json")))
    )
    media_type = post.get("media_type") or MEDIA_COPY
    photo_url = (post.get("photo_url") or "").strip()
    photo_file_id = (post.get("photo_file_id") or "").strip()
    test_chat = int(post.get("test_chat_id") or 0)
    test_msg = int(post.get("test_msg_id") or 0)

    # ------------------------------------------------------------------
    #  حالت کپی از چنل تست: دقیق‌ترین «کپی در آخرین لحظه»
    # ------------------------------------------------------------------
    if media_type == MEDIA_COPY and test_chat and test_msg:
        try:
            copied = await bot.copy_message(
                chat_id=main_chat,
                from_chat_id=test_chat,
                message_id=test_msg,
            )
            message_id = int(getattr(copied, "message_id", copied))
            if markup is not None:
                await bot.edit_message_reply_markup(
                    chat_id=main_chat,
                    message_id=message_id,
                    reply_markup=markup,
                )
            return PublishResult(
                ok=True, message_id=message_id, mode_used=MEDIA_COPY
            )
        except Exception as exc:  # noqa: BLE001 — پیام حذف‌شده یا خطای تلگرام
            logger.warning(
                "کپی پیام چنل تست برای پست %s ناموفق بود، fallback به متن: %s",
                post_id,
                exc,
            )
            media_type = MEDIA_NONE

    # ------------------------------------------------------------------
    #  حالت‌های مبتنی بر متن
    # ------------------------------------------------------------------
    if not text.strip():
        return PublishResult(ok=False, error="متن پست خالی است.")

    if media_type == MEDIA_PHOTO and photo_file_id:
        if len(text) <= MAX_CAPTION:
            try:
                sent = await bot.send_photo(
                    chat_id=main_chat,
                    photo=photo_file_id,
                    caption=text,
                    caption_entities=_caption_entities(
                        entities, py_index_to_utf16(text, MAX_CAPTION)
                    ),
                    reply_markup=markup,
                )
                return PublishResult(
                    ok=True, message_id=sent.message_id, mode_used=MEDIA_PHOTO
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("ارسال عکس پست %s ناموفق بود: %s", post_id, exc)
                return PublishResult(ok=False, error=str(exc))

        # متن از ۱۰۲۴ کاراکتر بیشتر است: عکس بدون کپشن + متن در پیام بعدی
        try:
            await bot.send_photo(
                chat_id=main_chat,
                photo=photo_file_id,
            )
            sent = await bot.send_message(
                chat_id=main_chat,
                text=text,
                entities=entities,
                reply_markup=markup,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
            return PublishResult(
                ok=True, message_id=sent.message_id, mode_used=MEDIA_PHOTO
            )
        except Exception as exc:  # noqa: BLE001
            return PublishResult(ok=False, error=str(exc))

    if media_type == MEDIA_LINK and photo_url:
        preview = LinkPreviewOptions(
            url=photo_url,
            prefer_large_media=True,
            show_above_text=True,
        )
    else:
        preview = LinkPreviewOptions(is_disabled=True)

    try:
        sent = await bot.send_message(
            chat_id=main_chat,
            text=text,
            entities=entities,
            link_preview_options=preview,
            reply_markup=markup,
        )
        return PublishResult(
            ok=True,
            message_id=sent.message_id,
            mode_used=MEDIA_LINK if (media_type == MEDIA_LINK and photo_url) else MEDIA_NONE,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("ارسال متن پست %s ناموفق بود: %s", post_id, exc)
        return PublishResult(ok=False, error=str(exc))


async def send_post_preview(
    bot,
    chat_id,
    post: Dict[str, Any],
    buttons: Optional[List[Dict[str, Any]]] = None,
) -> Optional[int]:
    """ارسال پیش‌نمایش پست در پی‌وی ادمین (برای بررسی قبل از انتشار)."""
    if buttons is None:
        buttons = deserialize_buttons(post.get("buttons_json"))
    markup = build_buttons_markup(buttons, post_id=int(post.get("id") or 0))
    text = post.get("text") or ""
    entities = dicts_to_entities(
        entities_to_utf16(text, json_to_entities(post.get("entities_json")))
    )

    photo_url = (post.get("photo_url") or "").strip()
    media_type = post.get("media_type") or MEDIA_COPY

    if media_type == MEDIA_LINK and photo_url:
        preview = LinkPreviewOptions(
            url=photo_url, prefer_large_media=True, show_above_text=True
        )
    else:
        preview = LinkPreviewOptions(is_disabled=True)

    try:
        sent = await bot.send_message(
            chat_id=chat_id,
            text=text or "(پست بدون متن)",
            entities=entities,
            link_preview_options=preview,
            reply_markup=markup,
        )
        return sent.message_id
    except Exception as exc:  # noqa: BLE001
        logger.warning("ارسال پیش‌نمایش ناموفق بود: %s", exc)
        return None