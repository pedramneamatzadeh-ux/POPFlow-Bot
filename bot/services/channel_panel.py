"""پنل پین‌شده در چنل تست: نمای ۷ روز آینده + نمای روزانه با دکمهٔ لینک هر پست.

طراحی (بر اساس درخواست مالک):
  • پنل داخل چنل تست پین می‌شود و برنامهٔ ۷ روز آینده را نشان می‌دهد.
  • با زدن دکمهٔ هر روز، پست‌های همان روز با دکمهٔ لینک‌پسرت نمایش داده می‌شوند.
  • دکمهٔ هر پست، لینک مستقیم پیام در چنل تست است (t.me/c هم برای کانال خصوصی کار می‌کند).
  • فقط ادمین‌ها/مالک به دکمه‌های پنل پاسخ می‌گیرند؛ بقیه فقط پنل را می‌بینند.
"""

import asyncio
import html
import logging
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

from ..config import config
from ..constants import (
    STATUS_CONFIRMED,
    STATUS_FAILED,
    STATUS_PUBLISHED,
    STATUS_TENTATIVE,
    Msg,
)
from ..database import db
from ..utils import (
    TEHRAN_TZ,
    _gregorian_to_jalali,
    build_message_link,
    now_tehran,
    weekday_fa,
)

logger = logging.getLogger(__name__)

WEEK_DAYS = 7
MAX_DAY_BUTTONS = 10

PANEL_TITLE = "🎬 <b>پنل POPFlow</b> — مدیریت پست‌های چنل تست"
STATUS_ICONS = {
    STATUS_TENTATIVE: "⏳",
    STATUS_CONFIRMED: "✅",
    STATUS_PUBLISHED: "📤",
    STATUS_FAILED: "⚠️",
}

_refresh_task: Optional[asyncio.Task] = None
_refresh_scheduled_at: float = 0.0


# ---------------------------------------------------------------------------
#  کمکی‌های تاریخ و متن
# ---------------------------------------------------------------------------
def _jalali_short(day: date) -> str:
    jy, jm, jd = _gregorian_to_jalali(day.year, day.month, day.day)
    return f"{jy}/{jm:02d}/{jd:02d}"


def _day_label(day: date, today: date) -> str:
    delta = (day - today).days
    if delta == 0:
        return "امروز"
    if delta == 1:
        return "فردا"
    return weekday_fa(datetime(day.year, day.month, day.day))


def _status_badge(status: str) -> str:
    return STATUS_ICONS.get(status, "•")


def _post_title(post: Dict[str, Any]) -> str:
    name = (post.get("anime_name") or "").strip() or "بدون نام"
    parts = []
    if post.get("season"):
        parts.append(f"S{post['season']}")
    if post.get("part"):
        parts.append(f"P{post['part']}")
    if parts:
        return f"{name} ({' / '.join(parts)})"
    return name


def _test_channel_info() -> Dict[str, Any]:
    channel = db.get_channel("test") or {}
    return {
        "chat_id": int(channel.get("chat_id") or 0),
        "username": channel.get("username") or "",
    }


def _post_link(post: Dict[str, Any]) -> Optional[str]:
    test_chat = int(post.get("test_chat_id") or 0)
    test_msg = int(post.get("test_msg_id") or 0)
    if not (test_chat and test_msg):
        return None
    username = ""
    channel = db.get_channel("test") or {}
    if int(channel.get("chat_id") or 0) == test_chat:
        username = channel.get("username") or ""
    return build_message_link(test_chat, username, test_msg)


# ---------------------------------------------------------------------------
#  ساخت متن و کیبورد
# ---------------------------------------------------------------------------
def build_week_view() -> Tuple[str, InlineKeyboardMarkup]:
    today = now_tehran().date()
    rows: List[Tuple[str, date, List[Dict[str, Any]]]] = []

    for offset in range(WEEK_DAYS):
        day = today + timedelta(days=offset)
        key = day.isoformat()
        rows.append((key, day, db.list_by_date(key)))

    lines = [PANEL_TITLE, "━━━━━━━━━━━━━━━━", "📅 <b>برنامهٔ ۷ روز آینده</b>"]

    for key, day, posts in rows:
        label = _day_label(day, today)
        count = len(posts)
        icon = "📌" if label == "امروز" else "•"
        lines.append(f"{icon} {label} — {_jalali_short(day)}: {count} پست")

    unscheduled = db.count_unscheduled()
    lines.append("")
    if unscheduled:
        lines.append(f"⏳ <b>بدون زمان:</b> {unscheduled} پست (در پی‌وی مدیریت کن)")
    else:
        lines.append("✅ همهٔ پست‌ها زمان دارند")

    keyboard_rows: List[List[InlineKeyboardButton]] = []
    first_row: List[InlineKeyboardButton] = []
    for index, (key, day, posts) in enumerate(rows):
        label = _day_label(day, today)
        first_row.append(
            InlineKeyboardButton(
                label, callback_data=f"cp:d:{key}", style="primary"
            )
        )
        if len(first_row) == 4:
            keyboard_rows.append(first_row)
            first_row = []
    if first_row:
        keyboard_rows.append(first_row)

    keyboard_rows.append(
        [
            InlineKeyboardButton(
                "🔄 بروزرسانی", callback_data="cp:r", style="primary"
            ),
            InlineKeyboardButton("📌 پین", callback_data="cp:p", style="success"),
        ]
    )

    return "\n".join(lines), InlineKeyboardMarkup(keyboard_rows)


def build_day_view(date_key: str) -> Tuple[str, InlineKeyboardMarkup]:
    try:
        day = date.fromisoformat(date_key)
    except ValueError:
        return build_week_view()

    today = now_tehran().date()
    posts = db.list_by_date(date_key)

    header = f"📅 <b>{_day_label(day, today)}</b> — {_jalali_short(day)} ({day.year}/{day.month:02d}/{day.day:02d})"
    lines = [header, "━━━━━━━━━━━━━━━━"]

    keyboard_rows: List[List[InlineKeyboardButton]] = []

    if not posts:
        lines.append("برای این روز پستی ثبت نشده است.")
    else:
        lines.append(f"📌 <b>{len(posts)} پست</b>")
        for post in posts[:MAX_DAY_BUTTONS]:
            time_text = post.get("slot_time") or "--:--"
            badge = _status_badge(post.get("status") or "")
            code = post.get("code") or ""
            lines.append(
                f"⏰ <b>{time_text}</b> {badge} «{html.escape(_post_title(post))}»"
                + (f"  <code>{html.escape(code)}</code>" if code else "")
            )

            label = f"{time_text} {_post_title(post)}"
            link = _post_link(post)
            if len(label) > MAX_BUTTON_TEXT_LENGTH:
                label = label[: MAX_BUTTON_TEXT_LENGTH - 1] + "…"
            if link:
                keyboard_rows.append(
                    [
                        InlineKeyboardButton(
                            label, url=link, style="primary"
                        )
                    ]
                )
            # اگر پست پیامی در چنل تست نداشته باشد (ثبت دستی)، دکمه‌ای ساخته نمی‌شود

        if len(posts) > MAX_DAY_BUTTONS:
            lines.append(f"… و {len(posts) - MAX_DAY_BUTTONS} پست دیگر")

    lines.append("")
    lines.append("💡 برای مدیریت کامل، در پی‌وی ربات «📂 مدیریت پست‌ها» را بزن.")

    keyboard_rows.append(
        [
            InlineKeyboardButton(
                "🔙 بازگشت به هفت روز", callback_data="cp:w", style="danger"
            ),
            InlineKeyboardButton(
                "🔄 بروزرسانی", callback_data="cp:r", style="primary"
            ),
        ]
    )

    return "\n".join(lines), InlineKeyboardMarkup(keyboard_rows)


# ---------------------------------------------------------------------------
#  ارسال / ویرایش / پین پنل
# ---------------------------------------------------------------------------
def _panel_ids() -> Tuple[Optional[int], Optional[int]]:
    chat_id = db.get_setting("panel_chat_id")
    message_id = db.get_setting("panel_msg_id")
    try:
        return (
            int(chat_id) if chat_id else None,
            int(message_id) if message_id else None,
        )
    except (TypeError, ValueError):
        return None, None


def _remember_panel(chat_id: int, message_id: int) -> None:
    db.set_setting("panel_chat_id", int(chat_id))
    db.set_setting("panel_msg_id", int(message_id))
    db.remember_bot_message(chat_id, message_id, "panel")


async def pin_panel_message(bot, chat_id: int, message_id: int) -> bool:
    try:
        await bot.pin_chat_message(
            chat_id=chat_id,
            message_id=message_id,
            disable_notification=True,
        )
        return True
    except TelegramError as exc:
        logger.warning("پین کردن پنل ناموفق بود: %s", exc)
        return False


async def send_or_update_panel(
    context: ContextTypes.DEFAULT_TYPE,
    *,
    pin: bool = True,
    force_new: bool = False,
) -> Tuple[bool, str]:
    """پنل را در چنل تست می‌سازد/به‌روزرسانی می‌کند. خروجی: (موفق, پیام)."""
    test_target = db.channel_target("test")
    if not test_target:
        return False, Msg.CHANNEL_PANEL_NO_TEST

    text, markup = build_week_view()
    _, old_message_id = _panel_ids()

    if old_message_id and not force_new:
        try:
            await context.bot.edit_message_text(
                chat_id=test_target,
                message_id=old_message_id,
                text=text,
                reply_markup=markup,
                parse_mode="HTML",
            )
            if pin:
                await pin_panel_message(context.bot, test_target, old_message_id)
            return True, Msg.CHANNEL_PANEL_SENT
        except BadRequest as exc:
            if "not modified" in str(exc).lower():
                return True, Msg.CHANNEL_PANEL_SENT
            logger.warning("ویرایش پنل ناموفق بود، پیام تازه فرستاده می‌شود: %s", exc)
        except TelegramError as exc:
            logger.warning("ویرایش پنل ناموفق بود: %s", exc)

    try:
        sent = await context.bot.send_message(
            chat_id=test_target,
            text=text,
            reply_markup=markup,
            parse_mode="HTML",
        )
    except TelegramError as exc:
        logger.warning("ارسال پنل به چنل تست ناموفق بود: %s", exc)
        return False, Msg.CHANNEL_PANEL_NO_PERM

    if isinstance(test_target, int):
        _remember_panel(int(test_target), int(sent.message_id))

    if pin:
        await pin_panel_message(context.bot, test_target, sent.message_id)

    return True, Msg.CHANNEL_PANEL_SENT


async def refresh_panel(bot, *, pin: bool = False) -> bool:
    """به‌روزرسانی بی‌صدا (بدون پیام به ادمین) — برای استفادهٔ پس‌زمینه."""
    test_target = db.channel_target("test")
    if not test_target:
        return False

    chat_id, message_id = _panel_ids()
    if not message_id:
        return False

    text, markup = build_week_view()
    try:
        await bot.edit_message_text(
            chat_id=test_target,
            message_id=message_id,
            text=text,
            reply_markup=markup,
            parse_mode="HTML",
        )
        if pin:
            await pin_panel_message(bot, test_target, message_id)
        return True
    except BadRequest as exc:
        if "not modified" in str(exc).lower():
            return True
        logger.warning("بروزرسانی پنل ناموفق بود: %s", exc)
    except TelegramError as exc:
        logger.warning("بروزرسانی پنل ناموفق بود: %s", exc)
    return False


def schedule_refresh(bot) -> None:
    """بروزرسانی پنل را با تأخیر کوتاه زمان‌بندی می‌کند (debounce)."""
    global _refresh_task, _refresh_scheduled_at

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return

    if _refresh_task is not None and not _refresh_task.done():
        return

    async def _runner() -> None:
        global _refresh_scheduled_at
        await asyncio.sleep(2.0)
        try:
            await refresh_panel(bot)
        except Exception:  # noqa: BLE001
            logger.debug("بروزرسانی پنل ناموفق بود", exc_info=True)

    _refresh_task = loop.create_task(_runner())


# ---------------------------------------------------------------------------
#  هندلر دکمه‌های پنل (در چنل تست)
# ---------------------------------------------------------------------------
async def handle_panel_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    query = update.callback_query
    if query is None:
        return

    user = update.effective_user
    if not config.is_admin(user.id if user else None):
        try:
            await query.answer(Msg.CHANNEL_PANEL_ADMIN_ONLY, show_alert=True)
        except Exception:  # noqa: BLE001
            pass
        return

    data = query.data or ""

    try:
        if data.startswith("cp:d:"):
            date_key = data.split(":", 2)[2]
            text, markup = build_day_view(date_key)
            await query.edit_message_text(
                text=text, reply_markup=markup, parse_mode="HTML"
            )
            await query.answer()
            return

        if data == "cp:w":
            text, markup = build_week_view()
            await query.edit_message_text(
                text=text, reply_markup=markup, parse_mode="HTML"
            )
            await query.answer()
            return

        if data == "cp:r":
            await query.answer("🔄 بروزرسانی شد")
            await refresh_panel(context.bot, pin=False)
            return

        if data == "cp:p":
            chat_id, message_id = _panel_ids()
            target = db.channel_target("test")
            if target and (message_id or query.message):
                pinned = await pin_panel_message(
                    context.bot,
                    target if isinstance(target, int) else chat_id,
                    message_id or query.message.message_id,
                )
                await query.answer(
                    "📌 پنل پین شد." if pinned else "❌ پین ناموفق بود.",
                    show_alert=not pinned,
                )
            return

        await query.answer()
    except BadRequest as exc:
        logger.warning("پاسخ به دکمهٔ پنل ناموفق بود: %s", exc)
        try:
            await query.answer("❌ پیام قدیمی است؛ پنل را دوباره باز کن.")
        except Exception:  # noqa: BLE001
            pass
    except TelegramError as exc:
        logger.warning("خطای تلگرام در هندلر پنل: %s", exc)
        try:
            await query.answer("❌ خطایی رخ داد.")
        except Exception:  # noqa: BLE001
            pass