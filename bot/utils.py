"""ابزارهای مشترک: ارقام، زمان تهران، لینک‌ها، پنل‌ها و ویرایش امن پیام."""

import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardMarkup
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

from .constants import MAX_PANEL_MESSAGES, Msg

logger = logging.getLogger(__name__)

TEHRAN_TZ = ZoneInfo("Asia/Tehran")

_DIGIT_TRANSLATION = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)

# تاریخ‌های شمسی برای نمایش
_JALALI_MONTHS = (
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
)

_WEEKDAYS_FA = (
    "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه", "شنبه", "یکشنبه",
)

# کلید فهرست پیام‌های پنل‌های باز در chat_data (الگوی ربات آپلودر — R15)
PANEL_MSG_KEY = "_panel_msgs"


def normalize_digits(text: Optional[str]) -> str:
    """ارقام فارسی/عربی متن را به ارقام انگلیسی تبدیل می‌کند."""
    return (text or "").translate(_DIGIT_TRANSLATION)


# ---------------------------------------------------------------------------
#  زمان
# ---------------------------------------------------------------------------
def now_tehran(now_utc: Optional[datetime] = None) -> datetime:
    base = now_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return base.astimezone(TEHRAN_TZ)


def utc_now_iso(now_utc: Optional[datetime] = None) -> str:
    base = now_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return base.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def parse_utc_iso(value: Optional[str]) -> Optional[datetime]:
    """رشتهٔ زمان را به datetimeaware UTC تبدیل می‌کند.

    هم قالب ذخیره‌شدهٔ دیتابیس («2026-12-31 20:00:00») و هم ISO با آفست
    («2026-12-31T20:00:00+00:00» / «...Z») پذیرفته می‌شود.
    """
    if not value:
        return None
    text = str(value).strip()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = datetime.strptime(
                text.replace("T", " ").split(".")[0].strip(),
                "%Y-%m-%d %H:%M:%S",
            )
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def tehran_from_utc(value: Optional[str]) -> Optional[datetime]:
    dt = parse_utc_iso(value)
    if dt is None:
        return None
    return dt.astimezone(TEHRAN_TZ)


def tehran_to_utc_iso(
    year: int, month: int, day: int, hour: int, minute: int
) -> str:
    """زمان تهران (میلادی) را به رشتهٔ UTC قابل‌ذخیره تبدیل می‌کند."""
    local = datetime(year, month, day, hour, minute, 0, tzinfo=TEHRAN_TZ)
    return local.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def tehran_date_key(value: Optional[str]) -> str:
    """تاریخ میلادیِ روزِ ارسال به وقت تهران — مثل «2026-12-28»."""
    local = tehran_from_utc(value)
    if local is None:
        return ""
    return local.strftime("%Y-%m-%d")


def _gregorian_to_jalali(gy: int, gm: int, gd: int) -> Tuple[int, int, int]:
    g_d_m = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    gy2 = gy - 1600
    gm2 = gm - 1
    gd2 = gd - 1
    g_day_no = (
        365 * gy2
        + (gy2 + 3) // 4
        - (gy2 + 99) // 100
        + (gy2 + 399) // 400
        + g_d_m[gm2]
        + gd2
    )
    j_day_no = g_day_no - 79
    j_np = j_day_no // 12053
    j_day_no %= 12053
    jy = 979 + 33 * j_np + 4 * (j_day_no // 1461)
    j_day_no %= 1461
    if j_day_no >= 366:
        jy += (j_day_no - 1) // 365
        j_day_no = (j_day_no - 1) % 365
    if j_day_no < 186:
        jm = 1 + j_day_no // 31
        jd = 1 + j_day_no % 31
    else:
        jm = 7 + (j_day_no - 186) // 30
        jd = 1 + (j_day_no - 186) % 30
    return jy, jm, jd


def fmt_tehran(value: Any, with_gregorian: bool = False) -> str:
    """مقدار UTC را به تاریخ شمسی + ساعت تهران تبدیل می‌کند.

    خروجی نمونه: «۱۴۰۵/۱۰/۰۷ — ۱۱:۰۰» (ارقام فارسی برای نمایش زیباتر).
    """
    local = tehran_from_utc(value) if isinstance(value, str) else None
    if local is None and isinstance(value, datetime):
        base = value
        if base.tzinfo is None:
            base = base.replace(tzinfo=timezone.utc)
        local = base.astimezone(TEHRAN_TZ)
    if local is None:
        return "نامشخص"

    jy, jm, jd = _gregorian_to_jalali(local.year, local.month, local.day)
    # صفرگذاری قبل از فارسیسازی رقمها انجام میشود؛ وگرنه «۰» با «0» ترکیب میشود
    text = (
        f"{_to_fa_digits(jy)}/{_to_fa_digits(f'{jm:02d}')}/{_to_fa_digits(f'{jd:02d}')}"
        f" — {_to_fa_digits(f'{local.hour:02d}')}:{_to_fa_digits(f'{local.minute:02d}')}"
    )
    if with_gregorian:
        text += f"  ({local.year}/{local.month:02d}/{local.day:02d})"
    return text


def _to_fa_digits(value: Any) -> str:
    table = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    return str(value).translate(table)


def weekday_fa(dt: datetime) -> str:
    """نام روز هفته (دوشنبه=۰ ... یکشنبه=۶)."""
    return _WEEKDAYS_FA[dt.weekday()]


def parse_time_input(raw_text: Optional[str]) -> Optional[Tuple[int, int]]:
    clean = normalize_digits((raw_text or "").strip())
    match = re.fullmatch(r"(\d{1,2})(?::(\d{1,2}))?", clean)
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2)) if match.group(2) is not None else 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def build_post_code(local_dt: datetime) -> str:
    """شناسهٔ یکتای پست: «#P20261228_1100» (تاریخ میلادی + ساعت:دقیقه به وقت تهران).

    دقیقه همیشه میآید (حتی اگر صفر باشد) تا شناسه دقیقاً همان لحظهٔ انتشار را
    نشان دهد و دو پست در یک ساعت هم با هم اشتباه نشوند؛ مثلاً ۲:۱۵ ⇒ «#P…_0215».
    """
    return (
        f"#P{local_dt.strftime('%Y%m%d')}"
        f"_{local_dt.hour:02d}{local_dt.minute:02d}"
    )


def code_from_utc(utc_iso: Optional[str]) -> str:
    local = tehran_from_utc(utc_iso)
    if local is None:
        return ""
    return build_post_code(local)


# ---------------------------------------------------------------------------
#  لینک پیام
# ---------------------------------------------------------------------------
def build_message_link(
    chat_id: Optional[int],
    username: Optional[str],
    message_id: Optional[int],
) -> Optional[str]:
    """لینک قابل‌کلیک پیام در تلگرام (برای کانال خصوصی هم با t.me/c کار می‌کند)."""
    if not message_id:
        return None
    if username:
        return f"https://t.me/{username.lstrip('@')}/{message_id}"
    if chat_id is None:
        return None
    raw_id = str(chat_id)
    if raw_id.startswith("-100"):
        raw_id = raw_id[4:]
    elif raw_id.startswith("-"):
        raw_id = raw_id[1:]
    return f"https://t.me/c/{raw_id}/{message_id}"


def shorten_text(text: Optional[str], limit: int = 80) -> str:
    clean = " ".join((text or "").split())
    if len(clean) <= limit:
        return clean
    return clean[: max(0, limit - 1)] + "…"


# ---------------------------------------------------------------------------
#  پیام‌های پنل (الگوی ربات آپلودر — ثبت برای بستن واقعی)
# ---------------------------------------------------------------------------
def register_panel_message(context: ContextTypes.DEFAULT_TYPE, message_id) -> None:
    if not message_id:
        return
    try:
        items = context.chat_data.setdefault(PANEL_MSG_KEY, [])
        if message_id in items:
            return
        items.append(message_id)
        if len(items) > MAX_PANEL_MESSAGES:
            del items[:-MAX_PANEL_MESSAGES]
    except (AttributeError, TypeError):
        pass


def pop_panel_messages(context: ContextTypes.DEFAULT_TYPE) -> List[int]:
    try:
        items = context.chat_data.pop(PANEL_MSG_KEY, None) or []
    except (AttributeError, TypeError):
        items = []
    return list(items)


async def close_panels(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    text: str = Msg.PANEL_CLOSED,
) -> int:
    """پیام‌های پنل‌های باز را به «پنل بسته شد» ویرایش می‌کند (بدون خطا)."""
    closed = 0
    for message_id in pop_panel_messages(context):
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                reply_markup=None,
            )
            closed += 1
        except Exception:  # noqa: BLE001 — پیام حذف‌شده/قدیمی نباید جلوی پنل جدید را بگیرد
            logger.debug("بستن پیام پنل %s ناموفق بود", message_id, exc_info=True)
    return closed


async def safe_edit_or_send(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    message_id: Optional[int] = None,
    parse_mode: Optional[str] = None,
    entities: Optional[List[Dict[str, Any]]] = None,
) -> int:
    """ویرایش پیام؛ اگر نشد پیام جدید می‌فرستد و آیدی پیام را برمی‌گرداند."""
    if message_id is not None:
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode=parse_mode,
                entities=entities,
            )
            return message_id
        except BadRequest as exc:
            if "not modified" in str(exc).lower():
                return message_id
            logger.warning("ویرایش پیام %s ناموفق: %s", message_id, exc)
        except TelegramError as exc:
            logger.warning("ویرایش پیام %s ناموفق: %s", message_id, exc)

    sent = await context.bot.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=reply_markup,
        parse_mode=parse_mode,
        entities=entities,
    )
    return sent.message_id


def entity_to_dict(entity: Any) -> Dict[str, Any]:
    try:
        return entity.to_dict()
    except Exception:  # noqa: BLE001
        return {}


def entities_to_json(entities: Optional[List[Any]]) -> str:
    import json

    data = [entity_to_dict(e) for e in (entities or [])]
    return json.dumps(data, ensure_ascii=False)


def json_to_entities(raw: Optional[str]) -> List[Any]:
    import json

    from telegram import MessageEntity

    if not raw:
        return []
    try:
        items = json.loads(raw)
    except (TypeError, ValueError):
        return []
    result: List[Any] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        try:
            entity = MessageEntity.de_json(item, None)
        except Exception:  # noqa: BLE001
            entity = None
        if entity is not None:
            result.append(entity)
    return result


def entities_dicts(entities: Optional[List[Any]]) -> List[Dict[str, Any]]:
    """لیست MessageEntity (یا dict) را به لیست dict استاندارد تبدیل می‌کند."""
    result: List[Dict[str, Any]] = []
    for entity in entities or []:
        if isinstance(entity, dict):
            result.append(entity)
        else:
            result.append(entity_to_dict(entity))
    return result


# ---------------------------------------------------------------------------
#  آفست‌های تلگرام بر حسب «واحد UTF-16» است، نه ایندکس کاراکتری پایتون!
#  هر ایموجی خارج از BMP (مثل 🏵 یا 📌) در UTF-16 دو واحد است ولی در پایتون یک
#  کاراکتر؛ اگر تبدیل نکنیم، هر ایموجی قبل از هدف، آفست را یکی به عقب می‌برد و
#  بولد/نقل‌قول روی جای اشتباه می‌افتد. پس:
#    ← از تلگرام می‌خوانیم: utf16 → پایتون
#    → به تلگرام می‌فرستیم: پایتون → utf16
# ---------------------------------------------------------------------------
def py_index_to_utf16(text: str, index: int) -> int:
    """ایندکس کاراکتری پایتون را به آفست UTF-16 تبدیل می‌کند."""
    index = max(0, min(int(index), len(text)))
    return len(text[:index].encode("utf-16-le")) // 2


def utf16_index_to_py(text: str, offset: int) -> int:
    """آفست UTF-16 را به ایندکس کاراکتری پایتون تبدیل می‌کند."""
    offset = int(offset)
    if offset <= 0:
        return 0
    units = 0
    for index, char in enumerate(text):
        units += 2 if ord(char) > 0xFFFF else 1
        if units >= offset:
            return index + 1
    return len(text)


def entities_to_utf16(
    text: str,
    entities: Optional[List[Any]],
) -> List[Dict[str, Any]]:
    """entityهای داخلی (ایندکس پایتون) را برای ارسال به تلگرام آماده می‌کند."""
    result: List[Dict[str, Any]] = []
    for item in entities or []:
        data = item if isinstance(item, dict) else entity_to_dict(item)
        try:
            offset = int(data.get("offset", 0))
            length = int(data.get("length", 0))
        except (TypeError, ValueError):
            continue
        start = py_index_to_utf16(text, offset)
        end = py_index_to_utf16(text, offset + length)
        new_item = dict(data)
        new_item["offset"] = start
        new_item["length"] = max(0, end - start)
        result.append(new_item)
    return result


def entities_from_utf16(
    text: str,
    entities: Optional[List[Any]],
) -> List[Dict[str, Any]]:
    """entityهای رسیده از تلگرام را به ایندکس پایتون تبدیل می‌کند."""
    result: List[Dict[str, Any]] = []
    for item in entities or []:
        data = item if isinstance(item, dict) else entity_to_dict(item)
        try:
            offset = int(data.get("offset", 0))
            length = int(data.get("length", 0))
        except (TypeError, ValueError):
            continue
        start = utf16_index_to_py(text, offset)
        end = utf16_index_to_py(text, offset + length)
        new_item = dict(data)
        new_item["offset"] = start
        new_item["length"] = max(0, end - start)
        result.append(new_item)
    return result


def merge_entities(
    base: List[Dict[str, Any]],
    added: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """ادغام entityها با حذف تکراری‌ها؛ ورودی مرتب و خروجی مرتب برمی‌گردد."""
    seen = set()
    merged: List[Dict[str, Any]] = []

    for entity in list(base or []) + list(added or []):
        try:
            etype = str(entity.get("type") or "")
            offset = int(entity.get("offset", 0))
            length = int(entity.get("length", 0))
        except (TypeError, ValueError, AttributeError):
            continue
        if not etype or length <= 0 or offset < 0:
            continue
        key = (etype, offset, length)
        if key in seen:
            continue
        seen.add(key)
        item = dict(entity)
        item["offset"] = offset
        item["length"] = length
        merged.append(item)

    merged.sort(key=lambda item: (item["offset"], -item["length"], item["type"]))
    return merged

def dicts_to_entities(items: Optional[List[Dict[str, Any]]]) -> List[Any]:
    """لیست dict (ساختار entity) را به MessageEntity تبدیل می‌کند."""
    from telegram import MessageEntity

    result: List[Any] = []
    for item in items or []:
        if isinstance(item, MessageEntity):
            result.append(item)
            continue
        if not isinstance(item, dict):
            continue
        try:
            entity = MessageEntity.de_json(dict(item), None)
        except Exception:  # noqa: BLE001
            entity = None
        if entity is not None:
            result.append(entity)
    return result


# ---------------------------------------------------------------------------
#  تشخیص مقصد چت (کانال/گروه) از فوروارد، @username یا آیدی عددی
# ---------------------------------------------------------------------------
_PUBLIC_MSG_LINK_RE = re.compile(
    r"^(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z0-9_]{3,})/(\d+)(?:\?.*)?$",
    re.I,
)
_PRIVATE_MSG_LINK_RE = re.compile(
    r"^(?:https?://)?(?:t\.me|telegram\.me)/c/(\d+)/(\d+)(?:\?.*)?$",
    re.I,
)
_PRIVATE_TME_RE = re.compile(r"^https?://(?:t\.me|telegram\.me)/c/\d+/\d+", re.I)


def normalize_photo_url(raw: Optional[str]) -> Tuple[Optional[str], str]:
    """لینک ورودی عکس/پست را بررسی و نرمال‌سازی می‌کند."""
    from urllib.parse import urlparse

    text = (raw or "").strip()
    if not text:
        return None, "empty"
    if any(ch.isspace() for ch in text):
        return None, "invalid"
    if text.startswith("@") and "/" in text:
        text = f"https://t.me/{text[1:]}"
    if text.lower().startswith(("t.me/", "telegram.me/")):
        text = f"https://{text}"
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None, "invalid"
    if "." not in parsed.netloc:
        return None, "invalid"
    if _PRIVATE_TME_RE.match(text):
        return None, "private"
    return text, ""


def extract_forward_post_link(message: Any) -> Tuple[Optional[str], str]:
    """از پیام فورواردی کانال عمومی لینک https://t.me/<username>/<id> می‌سازد."""
    origin = getattr(message, "forward_origin", None)
    if origin is not None:
        chat = getattr(origin, "chat", None)
        msg_id = getattr(origin, "message_id", None)
        if chat is not None and msg_id:
            username = getattr(chat, "username", None)
            if username:
                return f"https://t.me/{username}/{msg_id}", "ok"
            return None, "private_channel"
        sender_chat = getattr(origin, "sender_chat", None)
        if sender_chat is not None and msg_id:
            username = getattr(sender_chat, "username", None)
            if username:
                return f"https://t.me/{username}/{msg_id}", "ok"
            return None, "private_channel"

    fwd_chat = getattr(message, "forward_from_chat", None)
    fwd_msg_id = getattr(message, "forward_from_message_id", None)
    if fwd_chat is not None and fwd_msg_id:
        username = getattr(fwd_chat, "username", None)
        if username:
            return f"https://t.me/{username}/{fwd_msg_id}", "ok"
        return None, "private_channel"

    return None, "not_forward"


def resolve_chat_target(message: Any) -> Optional[Any]:
    """مقصد چت را از فوروارد، @username، لینک یا آیدی عددی استخراج می‌کند."""
    origin = getattr(message, "forward_origin", None)
    if origin is not None:
        chat = getattr(origin, "chat", None)
        if chat is not None:
            return chat.id
        sender_chat = getattr(origin, "sender_chat", None)
        if sender_chat is not None:
            return sender_chat.id

    if getattr(message, "forward_from_chat", None) is not None:
        return message.forward_from_chat.id

    raw_text = getattr(message, "text", None) or ""
    text = normalize_digits(raw_text.strip())
    if text.startswith("@") and len(text) > 1:
        return text

    match = _PUBLIC_MSG_LINK_RE.match(text)
    if match:
        return f"@{match.group(1)}"

    match = _PRIVATE_MSG_LINK_RE.match(text)
    if match:
        return int(f"-100{match.group(1)}")

    if re.fullmatch(r"-?\d+", text):
        return int(text)

    return None


def extract_forwarded_message_target(
    message: Any,
) -> Tuple[Optional[int], Optional[int]]:
    """(chat_id, message_id) پیام فورواردشده از کانال/سوپرگروه را برمی‌گرداند."""
    origin = getattr(message, "forward_origin", None)
    if origin is not None:
        msg_id = getattr(origin, "message_id", None)
        chat = getattr(origin, "chat", None) or getattr(origin, "sender_chat", None)
        if chat is not None and msg_id:
            return int(chat.id), int(msg_id)

    fwd_chat = getattr(message, "forward_from_chat", None)
    fwd_mid = getattr(message, "forward_from_message_id", None)
    if fwd_chat is not None and fwd_mid:
        return int(fwd_chat.id), int(fwd_mid)
    return None, None


def forwarded_user_id(message: Any) -> Optional[int]:
    origin = getattr(message, "forward_origin", None)
    if origin is not None:
        user = getattr(origin, "sender_user", None)
        if user is not None:
            return user.id
    if getattr(message, "forward_from", None) is not None:
        return message.forward_from.id
    return None


def parse_telegram_message_link(
    raw: Optional[str],
) -> Tuple[Any, Optional[int]]:
    """لینک پیام عمومی/خصوصی را به (chat_target, message_id) تبدیل می‌کند."""
    text = (raw or "").strip()
    if not text:
        return None, None

    match = _PRIVATE_MSG_LINK_RE.match(text)
    if match:
        return int(f"-100{match.group(1)}"), int(match.group(2))

    match = _PUBLIC_MSG_LINK_RE.match(text)
    if match:
        username = match.group(1)
        if username.lower() in ("c", "s", "addstickers", "joinchat", "boost"):
            return None, None
        return f"@{username}", int(match.group(2))

    return None, None
