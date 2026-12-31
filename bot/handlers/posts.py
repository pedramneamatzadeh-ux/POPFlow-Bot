"""دیسپچر دکمه‌های پنل مدیریت پست‌ها در پی‌وی + دکمه‌های پاپ‌آپ کانال."""

import logging
from typing import Any, Dict, Optional

from telegram import InlineKeyboardMarkup, Update
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

from ..config import config
from ..constants import (
    MAX_BUTTONS,
    META_APPROVED,
    META_REJECTED,
    MEDIA_COPY,
    MEDIA_LINK,
    MEDIA_NONE,
    MEDIA_PHOTO,
    Msg,
)
from ..database import db
from ..keyboards import ib
from ..services.buttons import (
    deserialize_buttons,
    find_index_by_uid,
    move_button,
    normalize_buttons,
    serialize_buttons,
)
from ..services.sched import (
    clear_draft,
    draft_local,
    get_draft,
    set_draft,
)
from ..services.post_flow import (
    clear_tentative_time,
    create_post_from_message,
    notify_new_post,
    set_tentative_time,
)
from ..services.pv import PV_PANEL_KEY, clear_flow, close_panel, render_panel
from ..services.slots import validate_future_schedule
from ..utils import json_to_entities, utc_now_iso
from ..views import (
    build_button_inspector_view,
    build_button_type_view,
    build_buttons_view,
    build_cancel_confirm_view,
    build_confirm_publish_view,
    build_delete_confirm_view,
    build_image_view,
    build_meta_view,
    build_post_detail_view,
    build_posts_list_view,
    build_schedule_done_view,
    build_schedule_hour_view,
    build_schedule_minute_view,
    build_schedule_month_view,
    build_schedule_panel_view,
    build_schedule_prompt_view,
)

logger = logging.getLogger(__name__)

META_EDITABLE_FIELDS = (
    "anime_name", "season", "part", "episodes", "score", "genres",
    "age_rating", "release_year", "release_season", "studio",
)

META_DB_FIELDS = (
    "score", "genres", "age_rating", "release_year", "release_season",
    "studio", "summary",
)


# ---------------------------------------------------------------------------
#  کمکی‌ها
# ---------------------------------------------------------------------------
async def _answer(query, text: Optional[str] = None, alert: bool = False) -> None:
    try:
        await query.answer(text, show_alert=alert)
    except Exception:  # noqa: BLE001 — callback منقضی‌شده نباید خطا بدهد
        logger.debug("پاسخ callback ناموفق بود", exc_info=True)


async def _render(
    query,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    markup: InlineKeyboardMarkup,
) -> None:
    """ویرایش پیام پنل (یا ارسال پیام تازه اگر پیام قابل ویرایش نبود)."""
    message = query.message
    if message is not None:
        try:
            await query.edit_message_text(
                text=text, reply_markup=markup, parse_mode="HTML"
            )
            context.user_data[PV_PANEL_KEY] = message.message_id
            return
        except BadRequest as exc:
            if "not modified" in str(exc).lower():
                return
            logger.debug("ویرایش پنل ناموفق بود: %s", exc)
        except TelegramError as exc:
            logger.debug("ویرایش پنل ناموفق بود: %s", exc)

    chat_id = message.chat.id if message is not None else None
    if chat_id is None:
        return
    sent = await context.bot.send_message(
        chat_id=chat_id, text=text, reply_markup=markup, parse_mode="HTML"
    )
    context.user_data[PV_PANEL_KEY] = sent.message_id


async def _prompt_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[ib("❌ انصراف", callback_data="flow:cancel", style="danger")]]
    )


def _button_index(post: Dict[str, Any], key: Any) -> int:
    """اندیس دکمه را از روی کلید callback (uid پایدار یا ایندکس) پیدا می‌کند."""
    buttons = normalize_buttons(deserialize_buttons(post.get("buttons_json")))
    return find_index_by_uid(buttons, str(key))


async def _send_prompt(
    query,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
) -> None:
    """پیام راهنمای ورودی را داخل همان پیام پنل نشان می‌دهد (بدون پیام تازه)."""
    message = query.message
    if message is not None:
        try:
            await query.edit_message_text(
                text=text,
                reply_markup=await _prompt_markup(),
                parse_mode="HTML",
            )
            context.user_data[PV_PANEL_KEY] = message.message_id
            return
        except BadRequest as exc:
            if "not modified" in str(exc).lower():
                return
            logger.debug("ویرایش پیام راهنما ناموفق بود: %s", exc)
        except TelegramError as exc:
            logger.debug("ویرایش پیام راهنما ناموفق بود: %s", exc)

    chat_id = message.chat.id if message is not None else None
    if chat_id is None:
        return
    sent = await context.bot.send_message(
        chat_id=chat_id,
        text=text,
        parse_mode="HTML",
        reply_markup=await _prompt_markup(),
    )
    context.user_data[PV_PANEL_KEY] = sent.message_id


def _get_post_or_answer(query, post_id: int) -> Optional[Dict[str, Any]]:
    post = db.get_post(post_id)
    return post


async def _show_detail(
    query,
    context: ContextTypes.DEFAULT_TYPE,
    post_id: int,
) -> None:
    post = db.get_post(post_id)
    if not post:
        await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
        return
    text, markup = build_post_detail_view(post)
    await _render(query, context, text, markup)


async def _show_list(
    query,
    context: ContextTypes.DEFAULT_TYPE,
    status_filter: str,
    page: int,
) -> None:
    posts = db.list_posts(status_filter, page, config.PAGE_SIZE)
    total = db.count_posts(status_filter)
    text, markup = build_posts_list_view(
        posts, page, total, status_filter, config.PAGE_SIZE
    )
    await _render(query, context, text, markup)


async def _show_buttons(
    query,
    context: ContextTypes.DEFAULT_TYPE,
    post_id: int,
) -> None:
    post = db.get_post(post_id)
    if not post:
        await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
        return
    text, markup = build_buttons_view(post)
    await _render(query, context, text, markup)


async def _show_meta(
    query,
    context: ContextTypes.DEFAULT_TYPE,
    post_id: int,
    edit_mode: bool = False,
) -> None:
    post = db.get_post(post_id)
    if not post:
        await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
        return
    text, markup = build_meta_view(post, edit_mode=edit_mode)
    await _render(query, context, text, markup)


async def _show_image(
    query,
    context: ContextTypes.DEFAULT_TYPE,
    post_id: int,
) -> None:
    post = db.get_post(post_id)
    if not post:
        await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
        return
    text, markup = build_image_view(post)
    await _render(query, context, text, markup)


# ---------------------------------------------------------------------------
#  دکمه‌های پاپ‌آپ روی پست‌های منتشرشده
# ---------------------------------------------------------------------------
async def _handle_popup(
    query,
    context: ContextTypes.DEFAULT_TYPE,
    data: str,
) -> None:
    parts = data.split(":")
    try:
        post_id = int(parts[1])
        index = int(parts[2])
    except (IndexError, ValueError):
        await _answer(query)
        return

    post = db.get_post(post_id)
    buttons = deserialize_buttons(post.get("buttons_json")) if post else []
    normalized = normalize_buttons(buttons)
    if not (0 <= index < len(normalized)):
        await _answer(query)
        return

    item = normalized[index]
    if item.get("type") == "popup":
        await _answer(query, item.get("popup_text") or "این دکمه نمایشی است", alert=True)
    else:
        await _answer(query)


# ---------------------------------------------------------------------------
#  ثبت پیام غیرپستی به‌عنوان پست
# ---------------------------------------------------------------------------
async def _handle_register_non_post(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    query,
    data: str,
) -> None:
    parts = data.split(":")
    try:
        chat_id = int(parts[1])
        message_id = int(parts[2])
    except (IndexError, ValueError):
        await _answer(query, "❌ شناسه نامعتبر است.", alert=True)
        return

    inbox = db.get_inbox(chat_id, message_id)
    if not inbox:
        await _answer(query, "❌ این پیام دیگر در دسترس نیست.", alert=True)
        return

    if db.get_post_by_test_message(chat_id, message_id):
        db.mark_inbox_handled(chat_id, message_id)
        await _answer(query, "ℹه این پیام قبلاً ثبت شده است.", alert=True)
        return

    entities = json_to_entities(inbox.get("entities_json"))
    post_id = create_post_from_message(
        context,
        chat_id=chat_id,
        message_id=message_id,
        text=inbox.get("text") or "",
        entities=[entity.to_dict() for entity in entities],
        created_by=update.effective_user.id if update.effective_user else 0,
    )
    db.mark_inbox_handled(chat_id, message_id)

    post = db.get_post(post_id)
    if post:
        await notify_new_post(context, post)

    if query.message is not None:
        try:
            await query.edit_message_text(
                "✅ این پیام به‌عنوان پست ثبت شد و در پی‌وی برایت ارسال شد.",
                reply_markup=None,
            )
        except (BadRequest, TelegramError):
            pass
    await _answer(query, "✅ ثبت شد")


# ---------------------------------------------------------------------------
#  دیسپچر اصلی
# ---------------------------------------------------------------------------
async def dispatch_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    query = update.callback_query
    if query is None:
        return

    data = query.data or ""

    # دکمه‌های پاپ‌آپ روی پست‌های کانال: برای همهٔ اعضا کار می‌کنند
    if data.startswith("pop:"):
        await _handle_popup(query, context, data)
        return

    user = update.effective_user
    if not config.is_admin(user.id if user else None):
        await _answer(query, Msg.ACCESS_DENIED, alert=True)
        return

    try:
        await _dispatch(update, context, query, data)
    except Exception:  # noqa: BLE001 — خطای پیش‌بینی‌نشده نباید هندلر را بخواباند
        logger.exception("خطا در پردازش callback %s", data)
        await _answer(query, "❌ خطایی رخ داد؛ دوباره تلاش کن.", alert=True)


async def _dispatch(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    query,
    data: str,
) -> None:
    parts = data.split(":")
    action = parts[0]

    # ----------------------------------------------------------------
    #  انصراف از ورودی جاری
    # ----------------------------------------------------------------
    if data == "flow:cancel":
        flow = context.user_data.pop("flow", None) or {}
        clear_flow(context)
        await _answer(query, "❌ لغو شد")

        # برگرداندن پنل به صفحهٔ درست (همان صفحه‌ای که از آن آمده بودیم)
        post = None
        if flow.get("post_id"):
            post = db.get_post(int(flow["post_id"]))
        if post:
            back = flow.get("back") or ""
            if back == "meta" or flow.get("kind") == "meta_edit":
                text, markup = build_meta_view(post, edit_mode=True)
            elif back == "buttons":
                text, markup = build_buttons_view(post)
            elif back == "schedule":
                draft = get_draft(context, int(post["id"]))
                text, markup = build_schedule_panel_view(
                    post, draft, existing_iso=post.get("tentative_at") or ""
                )
            elif back == "image":
                text, markup = build_image_view(post)
            else:
                text, markup = build_post_detail_view(post)
            await render_panel(context, update.effective_chat.id, text, markup)

        # پیام راهنما (که دکمهٔ انصراف دارد) دیگر لازم نیست
        message = query.message
        panel_id = context.user_data.get(PV_PANEL_KEY)
        if message is not None and message.message_id != panel_id:
            try:
                await message.delete()
            except Exception:  # noqa: BLE001
                logger.debug("حذف پیام انصراف ناموفق بود", exc_info=True)
        return

    # ----------------------------------------------------------------
    #  منوی اصلی / بستن پنل
    # ----------------------------------------------------------------
    if data == "pmain":
        clear_flow(context)
        await _answer(query)
        await close_panel(context, update.effective_chat.id)
        await context.bot.send_message(
            chat_id=update.effective_chat.id,
            text=Msg.MAIN_MENU_PROMPT,
            reply_markup=_main_menu(update),
        )
        return

    # ----------------------------------------------------------------
    #  لیست پست‌ها
    # ----------------------------------------------------------------
    if action == "pl" and len(parts) >= 3:
        status_filter = parts[1]
        try:
            page = int(parts[2])
        except ValueError:
            page = 0
        clear_flow(context)
        await _answer(query)
        await _show_list(query, context, status_filter, page)
        return

    # ----------------------------------------------------------------
    #  ثبت دستی پست
    # ----------------------------------------------------------------
    if data == "padd":
        await _answer(query)
        context.user_data["flow"] = {"kind": "manual_post"}
        await _send_prompt(query, context, Msg.MANUAL_PROMPT)
        return

    # ----------------------------------------------------------------
    #  جزئیات پست
    # ----------------------------------------------------------------
    if action == "pd" and len(parts) == 2:
        clear_flow(context)
        await _answer(query)
        await _show_detail(query, context, _int(parts[1]))
        return

    # ----------------------------------------------------------------
    #  زمان‌بندی: پنل POPIC (ماه/روز/سال/ساعت/دقیقه + موقت/نهایی)
    # ----------------------------------------------------------------
    if action == "ps" and len(parts) == 2:
        clear_flow(context)
        await _answer(query)
        post = db.get_post(_int(parts[1]))
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        # پیش‌نویس قبلی نگه داشته می‌شود تا اگر ادمین از پنل خارج و برگردد، انتخابش نپرد
        draft = get_draft(context, int(post["id"]))
        text, markup = build_schedule_panel_view(
            post, draft, existing_iso=post.get("tentative_at") or ""
        )
        await _render(query, context, text, markup)
        return

    if action == "psm" and len(parts) in (2, 3):
        await _answer(query)
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        if len(parts) == 3:
            draft = set_draft(context, post_id, month=_int(parts[2]))
            text, markup = build_schedule_panel_view(
                post, draft, existing_iso=post.get("tentative_at") or ""
            )
            await _render(query, context, text, markup)
            return
        draft = get_draft(context, post_id)
        text, markup = build_schedule_month_view(post, draft)
        await _render(query, context, text, markup)
        return

    if action == "psd" and len(parts) == 2:
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        context.user_data["flow"] = {
            "kind": "sched_day",
            "post_id": post_id,
            "back": "schedule",
        }
        draft = get_draft(context, post_id)
        await _answer(query)
        text, markup = build_schedule_prompt_view(post, draft, "day")
        await _render(query, context, text, markup)
        return

    if action == "psy" and len(parts) == 2:
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        context.user_data["flow"] = {
            "kind": "sched_year",
            "post_id": post_id,
            "back": "schedule",
        }
        draft = get_draft(context, post_id)
        await _answer(query)
        text, markup = build_schedule_prompt_view(post, draft, "year")
        await _render(query, context, text, markup)
        return

    if action == "psh" and len(parts) in (2, 3):
        await _answer(query)
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        if len(parts) == 3:
            draft = set_draft(context, post_id, hour=_int(parts[2]))
            text, markup = build_schedule_panel_view(
                post, draft, existing_iso=post.get("tentative_at") or ""
            )
            await _render(query, context, text, markup)
            return
        draft = get_draft(context, post_id)
        text, markup = build_schedule_hour_view(post, draft)
        await _render(query, context, text, markup)
        return

    if action == "psn" and len(parts) in (2, 3):
        await _answer(query)
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        if len(parts) == 3:
            draft = set_draft(context, post_id, minute=_int(parts[2]))
            text, markup = build_schedule_panel_view(
                post, draft, existing_iso=post.get("tentative_at") or ""
            )
            await _render(query, context, text, markup)
            return
        draft = get_draft(context, post_id)
        text, markup = build_schedule_minute_view(post, draft)
        await _render(query, context, text, markup)
        return

    if action == "psu" and len(parts) == 2:
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        context.user_data["flow"] = {
            "kind": "sched_minute",
            "post_id": post_id,
            "back": "schedule",
        }
        draft = get_draft(context, post_id)
        await _answer(query)
        text, markup = build_schedule_prompt_view(post, draft, "minute")
        await _render(query, context, text, markup)
        return

    if action in ("psa", "psb") and len(parts) == 2:
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        draft = get_draft(context, post_id)
        local_dt = draft_local(draft)
        ok, error = validate_future_schedule(
            local_dt.year, local_dt.month, local_dt.day,
            local_dt.hour, local_dt.minute,
        )
        if not ok:
            await _answer(query, error, alert=True)
            return
        clash = db.post_at_slot(
            local_dt.strftime("%Y-%m-%d"),
            local_dt.strftime("%H:%M"),
            exclude_post_id=post_id,
        )
        if clash:
            await _answer(
                query,
                Msg.SCHED_SLOT_TAKEN.format(code=clash.get("code") or "—"),
                alert=True,
            )
            return

        await set_tentative_time(context, post_id, local_dt)
        if action == "psb":
            if not db.confirm_post(post_id, utc_now_iso()):
                await _answer(query, "❌ تأیید نهایی ناموفق بود.", alert=True)
                return
        await _answer(query, "✅ زمان‌بندی ثبت شد")
        clear_draft(context)
        post = db.get_post(post_id)
        if post:
            text, markup = build_schedule_done_view(post)
            await _render(query, context, text, markup)
        return

    if action == "psc" and len(parts) == 2:
        post_id = _int(parts[1])
        await _answer(query)
        clear_draft(context)
        post = db.get_post(post_id)
        if post and post.get("tentative_at"):
            await clear_tentative_time(context, post_id)
        post = db.get_post(post_id)
        if post:
            text, markup = build_post_detail_view(post)
            await _render(query, context, text, markup)
        return

    # ----------------------------------------------------------------
    #  تأیید نهایی انتشار / لغو / حذف / تلاش مجدد
    # ----------------------------------------------------------------
    if action == "pcf" and len(parts) == 2:
        clear_flow(context)
        await _answer(query)
        post = db.get_post(_int(parts[1]))
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        text, markup = build_confirm_publish_view(post)
        await _render(query, context, text, markup)
        return

    if action == "pcfy" and len(parts) == 2:
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post or not post.get("tentative_at"):
            await _answer(query, Msg.SCHED_PAST_ERROR, alert=True)
            return
        ok = db.confirm_post(post_id, utc_now_iso())
        if not ok:
            await _answer(query, "❌ تأیید ناموفق بود؛ وضعیت پست را بررسی کن.", alert=True)
            return
        await _answer(query, "✅ تأیید نهایی شد")
        from ..services.channel_panel import schedule_refresh

        schedule_refresh(context.bot)
        await _show_detail(query, context, post_id)
        return

    if action == "pcfn" and len(parts) == 2:
        await _answer(query)
        await _show_detail(query, context, _int(parts[1]))
        return

    if action == "pcx" and len(parts) == 2:
        clear_flow(context)
        await _answer(query)
        post = db.get_post(_int(parts[1]))
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        text, markup = build_cancel_confirm_view(post)
        await _render(query, context, text, markup)
        return

    if action == "pcxy" and len(parts) == 2:
        post_id = _int(parts[1])
        db.cancel_post(post_id)
        from ..services.channel_panel import schedule_refresh

        schedule_refresh(context.bot)
        await _answer(query, "🚫 پست لغو شد")
        await _show_detail(query, context, post_id)
        return

    if action == "pcxn" and len(parts) == 2:
        await _answer(query)
        await _show_detail(query, context, _int(parts[1]))
        return

    if action == "pr" and len(parts) == 2:
        post_id = _int(parts[1])
        ok = db.retry_post(post_id)
        await _answer(
            query,
            "🔄 در صف انتشار قرار گرفت" if ok else "❌ این پست قابل تلاش مجدد نیست.",
            alert=not ok,
        )
        await _show_detail(query, context, post_id)
        return

    if action == "pdel" and len(parts) == 2:
        clear_flow(context)
        await _answer(query)
        post = db.get_post(_int(parts[1]))
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        text, markup = build_delete_confirm_view(post)
        await _render(query, context, text, markup)
        return

    if action == "pdely" and len(parts) == 2:
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if post:
            dot_id = int(post.get("dot_msg_id") or 0)
            chat_id = int(post.get("test_chat_id") or 0)
            if dot_id and chat_id:
                try:
                    await context.bot.delete_message(
                        chat_id=chat_id, message_id=dot_id
                    )
                except (BadRequest, TelegramError):
                    pass
        db.delete_post(post_id)
        from ..services.channel_panel import schedule_refresh

        schedule_refresh(context.bot)
        await _answer(query, "🗑 پست حذف شد")
        await _show_list(query, context, "all", 0)
        return

    if action == "pdeln" and len(parts) == 2:
        await _answer(query)
        await _show_detail(query, context, _int(parts[1]))
        return

    # ----------------------------------------------------------------
    #  دکمه‌ها (پنل POPIC: چیدمان آینه‌ای + بازرس دکمه)
    # ----------------------------------------------------------------
    if action == "pb" and len(parts) == 2:
        clear_flow(context)
        await _answer(query)
        await _show_buttons(query, context, _int(parts[1]))
        return

    if action == "pbt" and len(parts) in (2, 3):
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        if len(parts) == 2:
            await _answer(query)
            text, markup = build_button_type_view(post)
            await _render(query, context, text, markup)
            return

        btn_type = parts[2]
        if btn_type not in ("url", "popup", "copy"):
            await _answer(query)
            return
        buttons = normalize_buttons(deserialize_buttons(post.get("buttons_json")))
        if len(buttons) >= MAX_BUTTONS:
            await _answer(
                query, Msg.BTN_LIMIT_REACHED.format(max=MAX_BUTTONS), alert=True
            )
            return
        context.user_data["flow"] = {
            "kind": "btn_text",
            "post_id": post_id,
            "btn_type": btn_type,
            "index": None,
            "back": "buttons",
        }
        await _answer(query)
        await _send_prompt(query, context, Msg.BTN_TEXT_PROMPT)
        return

    if action == "pbi" and len(parts) == 3:
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        index = _button_index(post, parts[2])
        if index < 0:
            await _answer(query, Msg.BTN_NOT_FOUND, alert=True)
            return
        text, markup = build_button_inspector_view(post, index)
        await _answer(query)
        await _render(query, context, text, markup)
        return

    if action == "pbe" and len(parts) == 3:
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        index = _button_index(post, parts[2])
        if index < 0:
            await _answer(query, Msg.BTN_NOT_FOUND, alert=True)
            return
        buttons = normalize_buttons(deserialize_buttons(post.get("buttons_json")))
        context.user_data["flow"] = {
            "kind": "btn_text",
            "post_id": post_id,
            "btn_type": None,
            "index": index,
            "uid": buttons[index].get("uid") if index < len(buttons) else None,
            "back": "buttons",
        }
        await _answer(query)
        await _send_prompt(query, context, Msg.BTN_TEXT_PROMPT)
        return

    if action == "pbv" and len(parts) == 3:
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        index = _button_index(post, parts[2])
        buttons = normalize_buttons(deserialize_buttons(post.get("buttons_json")))
        if not (0 <= index < len(buttons)):
            await _answer(query, "❌ دکمه پیدا نشد.", alert=True)
            return
        context.user_data["flow"] = {
            "kind": "btn_value",
            "post_id": post_id,
            "index": index,
            "uid": buttons[index].get("uid"),
            "back": "buttons",
        }
        btn_type = buttons[index].get("type", "url")
        label = buttons[index].get("text", "")
        if btn_type == "url":
            prompt = Msg.BTN_URL_PROMPT.format(label=label)
        elif btn_type == "popup":
            prompt = Msg.BTN_POPUP_PROMPT.format(label=label, max=200)
        else:
            prompt = Msg.BTN_COPY_PROMPT.format(label=label, max=256)
        await _answer(query)
        await _send_prompt(query, context, prompt)
        return

    if action == "pbs" and len(parts) == 4:
        post_id = _int(parts[1])
        style_raw = parts[3]
        style = None if style_raw == "none" else style_raw
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        buttons = normalize_buttons(deserialize_buttons(post.get("buttons_json")))
        index = _button_index(post, parts[2])
        if not (0 <= index < len(buttons)):
            await _answer(query, Msg.BTN_NOT_FOUND, alert=True)
            return
        buttons[index]["style"] = style
        db.update_post(post_id, buttons_json=serialize_buttons(buttons))
        await _answer(query, "✅ رنگ دکمه تغییر کرد")
        post = db.get_post(post_id)
        text, markup = build_button_inspector_view(post, index)
        await _render(query, context, text, markup)
        return

    if action == "pbm" and len(parts) == 4:
        post_id = _int(parts[1])
        direction = parts[3]
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        index = _button_index(post, parts[2])
        if index < 0:
            await _answer(query, Msg.BTN_NOT_FOUND, alert=True)
            return
        buttons, new_index = move_button(
            deserialize_buttons(post.get("buttons_json")), index, direction
        )
        db.update_post(post_id, buttons_json=serialize_buttons(buttons))
        await _answer(query)
        post = db.get_post(post_id)
        if post and 0 <= new_index < len(normalize_buttons(buttons)):
            # بعد از جابه‌جایی، همان دکمه در جای جدیدش باز می‌ماند
            text, markup = build_button_inspector_view(post, new_index)
            await _render(query, context, text, markup)
        else:
            await _show_buttons(query, context, post_id)
        return

    if action == "pbd" and len(parts) == 3:
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        buttons = normalize_buttons(deserialize_buttons(post.get("buttons_json")))
        index = _button_index(post, parts[2])
        if not (0 <= index < len(buttons)):
            await _answer(query, Msg.BTN_NOT_FOUND, alert=True)
            return
        buttons.pop(index)
        db.update_post(post_id, buttons_json=serialize_buttons(buttons))
        await _answer(query, Msg.BTN_DELETED)
        await _show_buttons(query, context, post_id)
        return

    # ----------------------------------------------------------------
    #  عکس / پیش‌نمایش
    # ----------------------------------------------------------------
    if action == "pi" and len(parts) == 2:
        clear_flow(context)
        await _answer(query)
        await _show_image(query, context, _int(parts[1]))
        return

    if action == "pim" and len(parts) == 3:
        post_id = _int(parts[1])
        mode = parts[2]
        if mode not in (MEDIA_COPY, MEDIA_LINK, MEDIA_PHOTO, MEDIA_NONE):
            await _answer(query)
            return
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        if mode == MEDIA_LINK and not (post.get("photo_url") or "").strip():
            await _answer(query, "⚠️ اول لینک عکس را ثبت کن.", alert=True)
            return
        if mode == MEDIA_PHOTO and not (post.get("photo_file_id") or "").strip():
            await _answer(
                query,
                "⚠️ اول عکسی آپلود کن (دکمهٔ «📷 آپلود عکس»).",
                alert=True,
            )
            return
        db.update_post(post_id, media_type=mode)
        await _answer(query, "✅ حالت رسانه ذخیره شد")
        await _show_image(query, context, post_id)
        return

    if action == "pia" and len(parts) in (2, 3):
        post_id = _int(parts[1])
        mode = parts[2] if len(parts) == 3 else "link"
        if mode == "photo":
            context.user_data["flow"] = {
                "kind": "image_photo",
                "post_id": post_id,
                "back": "image",
            }
            await _answer(query)
            await _send_prompt(query, context, Msg.IMG_PHOTO_PROMPT)
            return
        context.user_data["flow"] = {
            "kind": "image_link",
            "post_id": post_id,
            "back": "image",
        }
        await _answer(query)
        await _send_prompt(query, context, Msg.IMG_LINK_PROMPT)
        return

    # ----------------------------------------------------------------
    #  متادیتا
    # ----------------------------------------------------------------
    if action == "px" and len(parts) == 2:
        clear_flow(context)
        await _answer(query)
        await _show_meta(query, context, _int(parts[1]), edit_mode=False)
        return

    if action == "pxf" and len(parts) == 2:
        await _answer(query)
        await _show_meta(query, context, _int(parts[1]), edit_mode=True)
        return

    if action == "pxe" and len(parts) == 3:
        post_id = _int(parts[1])
        field = parts[2]
        if field not in META_EDITABLE_FIELDS:
            await _answer(query)
            return
        context.user_data["flow"] = {
            "kind": "meta_edit",
            "post_id": post_id,
            "field": field,
        }
        labels = {
            "anime_name": "نام انیمه",
            "season": "فصل",
            "part": "پارت",
            "episodes": "تعداد قسمت",
            "score": "امتیاز",
            "genres": "ژانر",
            "age_rating": "رده سنی",
            "release_year": "سال انتشار",
            "release_season": "فصل انتشار",
            "studio": "استودیو",
            "summary": "خلاصه داستان",
        }
        await _answer(query)
        await _send_prompt(
            query,
            context,
            Msg.META_EDIT_PROMPT.format(label=labels.get(field, field)),
        )
        return

    if action == "pxa" and len(parts) == 2:
        post_id = _int(parts[1])
        post = db.get_post(post_id)
        if not post:
            await _answer(query, Msg.POST_DETAIL_NOT_FOUND, alert=True)
            return
        anime_name = (post.get("anime_name") or "").strip()
        if not anime_name:
            await _answer(
                query,
                "⚠️ نام انیمه خالی است؛ اول از «ویرایش» نام را وارد کن.",
                alert=True,
            )
            return
        data = {field: post.get(field) or "" for field in META_DB_FIELDS}
        db.upsert_meta(
            anime_name=anime_name,
            season=post.get("season") or "",
            part=post.get("part") or "",
            data=data,
            post_id=post_id,
            approved_by=update.effective_user.id if update.effective_user else None,
        )
        db.update_post(post_id, meta_status=META_APPROVED)
        await _answer(query, "✅ متادیتا ثبت شد")
        await _show_meta(query, context, post_id, edit_mode=False)
        return

    if action == "pxr" and len(parts) == 2:
        post_id = _int(parts[1])
        db.update_post(post_id, meta_status=META_REJECTED)
        await _answer(query, "🚫 متادیتا رد شد")
        await _show_meta(query, context, post_id, edit_mode=False)
        return

    # ----------------------------------------------------------------
    #  ثبت پیام غیرپستی
    # ----------------------------------------------------------------
    if data.startswith("np_reg:"):
        await _handle_register_non_post(update, context, query, data)
        return

    # ----------------------------------------------------------------
    #  تنظیمات (owner)
    # ----------------------------------------------------------------
    if data.startswith("st:"):
        from .settings import settings_callback

        await settings_callback(update, context)
        return

    # ----------------------------------------------------------------
    #  دکمه‌های پنل چنل تست (وقتی از پی‌وی فشرده شوند)
    # ----------------------------------------------------------------
    if data.startswith("cp:"):
        from ..services.channel_panel import handle_panel_callback

        await handle_panel_callback(update, context)
        return

    await _answer(query)


def _int(value: str) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0


def _main_menu(update: Update):
    from ..keyboards import main_menu_for

    user = update.effective_user
    return main_menu_for(user.id if user else None)