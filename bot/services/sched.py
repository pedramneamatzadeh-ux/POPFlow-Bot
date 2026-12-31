"""پیش\u200cنویس زمان\u200cبندی پست (تاریخ میلادی + ساعت تهران).

پنل زمان\u200cبندی به سبک POPIC است: یک پیام واحد که دکمه\u200cهای «ماه / روز / سال /
ساعت / دقیقه» دارد و مقدار پیش\u200cفرضش «همین الان» است. تاریخ میلادی است و فقط
ساعت به وقت تهران حساب می\u200cشود.
"""

import calendar
from datetime import datetime
from typing import Any, Dict, Optional

from ..utils import TEHRAN_TZ, now_tehran, parse_utc_iso

GREGORIAN_MONTHS_FA = (
    "ژانویه", "فوریه", "مارس", "آوریل", "مه", "ژوئن",
    "ژوئیه", "اوت", "سپتامبر", "اکتبر", "نوامبر", "دسامبر",
)

DRAFT_KEY = "sched"


def month_name_fa(month: int) -> str:
    try:
        return GREGORIAN_MONTHS_FA[int(month) - 1]
    except (IndexError, ValueError):
        return str(month)


def days_in_month(year: int, month: int) -> int:
    try:
        return calendar.monthrange(int(year), int(month))[1]
    except (ValueError, calendar.IllegalMonthError):
        return 31


def default_draft() -> Dict[str, int]:
    """پیش\u200cفرض = همین الان (به وقت تهران)."""
    now = now_tehran()
    return {
        "year": now.year,
        "month": now.month,
        "day": now.day,
        "hour": now.hour,
        "minute": now.minute,
    }


def draft_from_utc(utc_iso: Optional[str]) -> Dict[str, int]:
    """از زمان ثبت\u200cشدهٔ پست؛ اگر نبود، همین الان."""
    local = None
    if utc_iso:
        parsed = parse_utc_iso(utc_iso)
        if parsed is not None:
            local = parsed.astimezone(TEHRAN_TZ)
    if local is None:
        return default_draft()
    return {
        "year": local.year,
        "month": local.month,
        "day": local.day,
        "hour": local.hour,
        "minute": local.minute,
    }


def get_draft(context: Any, post_id: int) -> Dict[str, int]:
    """پیش\u200cنویس جاری برای این پست را برمی\u200cگرداند (و اگر نبود می\u200cسازد)."""
    store = context.user_data.get(DRAFT_KEY) or {}
    if store.get("post_id") != int(post_id):
        from ..database import db

        post = db.get_post(int(post_id)) or {}
        store = {
            "post_id": int(post_id),
            **draft_from_utc(post.get("tentative_at")),
        }
        context.user_data[DRAFT_KEY] = store
    return store


def set_draft(context: Any, post_id: int, **values: int) -> Dict[str, int]:
    draft = get_draft(context, post_id)
    for key, value in values.items():
        if key in ("year", "month", "day", "hour", "minute") and value is not None:
            draft[key] = int(value)
    # اگر ماه/سال عوض شد و روز از حداکثر بیشتر شد، کمش کن
    draft["day"] = min(draft["day"], days_in_month(draft["year"], draft["month"]))
    draft["hour"] = max(0, min(23, draft["hour"]))
    draft["minute"] = max(0, min(59, draft["minute"]))
    context.user_data[DRAFT_KEY] = draft
    return draft


def clear_draft(context: Any) -> None:
    context.user_data.pop(DRAFT_KEY, None)


def draft_local(draft: Dict[str, int]) -> datetime:
    return datetime(
        int(draft["year"]), int(draft["month"]), int(draft["day"]),
        int(draft["hour"]), int(draft["minute"]), tzinfo=TEHRAN_TZ,
    )