"""انتساب خودکار اسلات زمانی (برای وقتی ادمین یادش می‌رود زمان پست را تنظیم کند)."""

from datetime import datetime, timedelta
from typing import Callable, List, Optional, Set, Tuple

from ..utils import TEHRAN_TZ


def parse_slot(slot: str) -> Optional[Tuple[int, int]]:
    text = (slot or "").strip()
    if ":" not in text:
        return None
    hour_raw, minute_raw = text.split(":", 1)
    if not (hour_raw.isdigit() and minute_raw.isdigit()):
        return None
    hour, minute = int(hour_raw), int(minute_raw)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def find_free_slot(
    slots: List[str],
    now_local: datetime,
    occupied_fn: Callable[[str], Set[str]],
    lookahead_days: int = 7,
    min_lead_minutes: int = 5,
) -> Optional[datetime]:
    """نزدیک‌ترین اسلات آزاد از الان به بعد را پیدا می‌کند.

    `occupied_fn(date_key)` مجموعهٔ ساعت‌های اشغال‌شدهٔ آن روز (مثل «11:00») را
    برمی‌گرداند. اگر تا `lookahead_days` روز آینده اسلات آزادی نباشد None.
    """
    if not slots:
        return None

    parsed: List[Tuple[int, int]] = []
    for slot in slots:
        value = parse_slot(slot)
        if value:
            parsed.append(value)

    for day_offset in range(max(1, lookahead_days)):
        day = (now_local + timedelta(days=day_offset)).date()
        date_key = day.isoformat()
        occupied = occupied_fn(date_key) or set()

        for hour, minute in parsed:
            candidate = datetime(
                day.year, day.month, day.day, hour, minute, tzinfo=TEHRAN_TZ
            )
            if candidate <= now_local + timedelta(minutes=min_lead_minutes):
                continue
            slot_time = f"{hour:02d}:{minute:02d}"
            if slot_time in occupied:
                continue
            return candidate

    return None

def validate_future_schedule(
    year: int,
    month: int,
    day: int,
    hour: int,
    minute: int,
    now_local: Optional[datetime] = None,
) -> Tuple[bool, str]:
    """اعتبارسنجی تاریخ/ساعت انتخابی؛ خروجی (آیا معتبر، پیام خطا)."""
    import calendar

    from ..constants import Msg
    from ..utils import now_tehran

    now = now_local or now_tehran()

    if not (1 <= int(month) <= 12):
        return False, Msg.SCHED_PAST_ERROR
    max_days = calendar.monthrange(int(year), int(month))[1]
    if not (1 <= int(day) <= max_days):
        return False, Msg.SCHED_MINUTE_PROMPT  # پیام عمومی؛ در UI روز نامعتبر دکمه ندارد
    if not (0 <= int(hour) <= 23 and 0 <= int(minute) <= 59):
        return False, Msg.SCHED_MINUTE_INVALID

    target = datetime(
        int(year), int(month), int(day), int(hour), int(minute),
        tzinfo=TEHRAN_TZ,
    )
    if target <= now:
        return False, Msg.SCHED_PAST_ERROR
    return True, ""
