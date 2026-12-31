"""مدل دکمه‌های شیشه‌ای (الگوی ربات POPIC) — لینک، پاپ‌آپ، کپی متن.

ساختار هر دکمه:
    {
      "text": "مشاهده",
      "type": "url" | "popup" | "copy",
      "style": None | "primary" | "success" | "danger",
      "row": 0,                 # شماره ردیف از صفر
      "url": "...",             # فقط برای url
      "popup_text": "...",      # فقط برای popup
      "copy_text": "...",       # فقط برای copy
    }
"""

import json
import logging
import uuid
from typing import Any, Dict, List, Optional, Tuple

from telegram import (
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

from ..constants import (
    BUTTON_STYLES,
    BUTTON_TYPES,
    DEFAULT_POPUP_TEXT,
    MAX_BUTTONS,
    MAX_BUTTONS_PER_ROW,
    MAX_BUTTON_TEXT_LENGTH,
    MAX_COPY_TEXT_LENGTH,
    MAX_POPUP_TEXT_LENGTH,
)

logger = logging.getLogger(__name__)

VALID_TYPES = BUTTON_TYPES
VALID_STYLES = (None,) + BUTTON_STYLES

STYLE_LABELS = {
    None: "⚪ معمولی (شفاف)",
    "primary": "🔵 آبی",
    "success": "🟢 سبز",
    "danger": "🔴 قرمز",
}

STYLE_ICONS = {
    None: "⚪",
    "primary": "🔵",
    "success": "🟢",
    "danger": "🔴",
}

TYPE_LABELS = {
    "url": "🔗 لینک‌دار",
    "popup": "💬 نمایشی (پاپ‌آپ)",
    "copy": "📋 کپی متن",
}

TYPE_ICONS = {
    "url": "🔗",
    "popup": "💬",
    "copy": "📋",
}

TYPE_ORDER = ("url", "popup", "copy")
STYLE_ORDER = (None, "primary", "success", "danger")


def normalize_button_item(
    raw: Dict[str, Any],
    default_row: int = 0,
) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None

    text = str(raw.get("text") or "").strip()
    if not text:
        return None

    btn_type = raw.get("type")
    if btn_type not in VALID_TYPES:
        if raw.get("url"):
            btn_type = "url"
        elif raw.get("copy_text"):
            btn_type = "copy"
        elif raw.get("popup_text") is not None:
            btn_type = "popup"
        else:
            return None

    style = raw.get("style")
    if style not in VALID_STYLES:
        style = None

    try:
        row = max(0, int(raw.get("row", default_row)))
    except (TypeError, ValueError):
        row = max(0, int(default_row))

    item: Dict[str, Any] = {
        "text": text[:MAX_BUTTON_TEXT_LENGTH],
        "type": btn_type,
        "style": style,
        "row": row,
    }
    uid = str(raw.get("uid") or "").strip()
    if uid:
        # هویت پایدار دکمه: بعد از جابه‌جایی هم همان دکمه شناخته می‌شود
        item["uid"] = uid[:32]
    if raw.get("_track"):
        # نشانگر موقت برای پیدا کردن دکمهٔ جابه‌جاشده بعد از مرتب‌سازی
        item["_track"] = True

    if btn_type == "url":
        url = str(raw.get("url") or "").strip()
        if not url:
            return None
        item["url"] = url
    elif btn_type == "popup":
        popup = str(raw.get("popup_text") or DEFAULT_POPUP_TEXT).strip()
        item["popup_text"] = (popup or DEFAULT_POPUP_TEXT)[:MAX_POPUP_TEXT_LENGTH]
    elif btn_type == "copy":
        copy_text = str(raw.get("copy_text") or "").strip()
        if not copy_text:
            return None
        item["copy_text"] = copy_text[:MAX_COPY_TEXT_LENGTH]

    return item


def normalize_buttons(
    buttons: Optional[List[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    """مرتب‌سازی بر اساس ردیف + فشرده‌سازی شماره ردیف‌ها + کنترل سقف هر ردیف."""
    if not buttons:
        return []

    normalized: List[Dict[str, Any]] = []
    for raw in buttons:
        item = normalize_button_item(raw)
        if item is not None:
            normalized.append(item)
    if not normalized:
        return []

    # ۱) مرتب‌سازی پایدار بر اساس شماره ردیف
    normalized.sort(key=lambda item: item["row"])

    # ۲) گروه‌بندی بر اساس شماره ردیف اصلی
    grouped: List[List[Dict[str, Any]]] = []
    current_row_key: Optional[int] = None
    for item in normalized:
        if item["row"] != current_row_key:
            grouped.append([])
            current_row_key = item["row"]
        grouped[-1].append(item)

    # ۳) شکستن ردیف‌های شلوغ‌تر از سقف + شماره‌گذاری فشرده
    result: List[Dict[str, Any]] = []
    row_index = 0
    for row_items in grouped:
        for start in range(0, len(row_items), MAX_BUTTONS_PER_ROW):
            chunk = row_items[start:start + MAX_BUTTONS_PER_ROW]
            for item in chunk:
                clone = dict(item)
                clone["row"] = row_index
                result.append(clone)
            row_index += 1

    return result[:MAX_BUTTONS]


def ensure_uids(buttons: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """به هر دکمه یک شناسهٔ پایدار می‌دهد (اگر نداشته باشد).

    باگ قدیمی POPIC این بود که دکمه‌ها فقط با ایندکس لیست شناخته می‌شدند؛ بعد از
    جابه‌جایی، ایندکس دکمهٔ اشتباه برای رنگ/ویرایش/حذف برمی‌گشت. با «uid» هر دکمه
    هویت خودش را دارد، حتی وقتی جای آن در چیدمان عوض شود.
    """
    for item in buttons:
        if not item.get("uid"):
            item["uid"] = "u" + uuid.uuid4().hex[:10]
    return buttons


def find_index_by_uid(
    buttons: List[Dict[str, Any]],
    key: str,
) -> int:
    """اندیس دکمه را از روی کلید callback پیدا می‌کند (uid یا ایندکس)."""
    key = str(key or "")
    for index, item in enumerate(buttons):
        if item.get("uid") and item["uid"] == key:
            return index
    if key.isdigit():
        index = int(key)
        if 0 <= index < len(buttons):
            return index
    return -1


def serialize_buttons(buttons: Optional[List[Dict[str, Any]]]) -> str:
    normalized = normalize_buttons(buttons)
    return json.dumps(ensure_uids(normalized), ensure_ascii=False)


def deserialize_buttons(raw_json: Optional[str]) -> List[Dict[str, Any]]:
    if not raw_json:
        return []
    try:
        data = json.loads(raw_json)
    except (TypeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return normalize_buttons(data)


def group_buttons_by_row(
    buttons: Optional[List[Dict[str, Any]]],
) -> List[List[Tuple[int, Dict[str, Any]]]]:
    """ردیف‌ها را به شکل [(index, button)] گروه‌بندی می‌کند."""
    normalized = normalize_buttons(buttons)
    rows: List[List[Tuple[int, Dict[str, Any]]]] = []
    for index, item in enumerate(normalized):
        row_index = item["row"]
        while len(rows) <= row_index:
            rows.append([])
        if len(rows[row_index]) >= MAX_BUTTONS_PER_ROW:
            rows.append([])
            row_index = len(rows) - 1
        rows[row_index].append((index, item))
    return rows


def build_buttons_markup(
    buttons: Optional[List[Dict[str, Any]]],
    post_id: Optional[int] = None,
) -> Optional[InlineKeyboardMarkup]:
    """ساخت InlineKeyboardMarkup از دکمه‌ها (None اگر دکمه‌ای نباشد)."""
    normalized = normalize_buttons(buttons)
    if not normalized:
        return None

    rows: List[List[InlineKeyboardButton]] = []
    for row_items in group_buttons_by_row(normalized):
        row: List[InlineKeyboardButton] = []
        for index, item in row_items:
            kwargs: Dict[str, Any] = {}
            btn_type = item["type"]

            if btn_type == "url":
                kwargs["url"] = item.get("url") or ""
            elif btn_type == "copy":
                kwargs["copy_text"] = CopyTextButton(
                    text=item.get("copy_text") or ""
                )
            elif btn_type == "popup":
                if post_id is not None:
                    kwargs["callback_data"] = f"pop:{int(post_id)}:{index}"
                else:
                    kwargs["callback_data"] = f"pop:0:{index}"

            style = item.get("style")
            if style:
                kwargs["style"] = style

            row.append(InlineKeyboardButton(item["text"], **kwargs))
        rows.append(row)

    return InlineKeyboardMarkup(rows)


def next_free_row(buttons: List[Dict[str, Any]]) -> int:
    if not buttons:
        return 0
    return max(item["row"] for item in buttons) + 1


def _track_index(buttons: List[Dict[str, Any]]) -> int:
    for index, item in enumerate(buttons):
        if item.pop("_track", False):
            return index
    return -1


def move_button(
    buttons: List[Dict[str, Any]],
    index: int,
    direction: str,
) -> Tuple[List[Dict[str, Any]], int]:
    """جابجایی دکمه: up/down (بین ردیف‌ها)، left/right (داخل ردیف)، new_row.

    خروجی: (فهرست جدید، ایندکس جدیدِ همان دکمه). ایندکس جدید مهم است چون بعد از
    جابه‌جایی ترتیب لیست عوض می‌شود وگرنه دکمهٔ اشتباه رنگ/ویرایش می‌گیرد.
    """
    normalized = normalize_buttons(buttons)
    if not (0 <= index < len(normalized)):
        return normalized, index

    normalized[index]["_track"] = True
    item = normalized[index]
    rows = group_buttons_by_row(normalized)

    current_row = 0
    current_col = 0
    for row_index, row_items in enumerate(rows):
        for col_index, (global_index, _) in enumerate(row_items):
            if global_index == index:
                current_row = row_index
                current_col = col_index
                break

    if direction == "new_row":
        item["row"] = len(rows)
        return _finish(normalized)

    if direction in ("left", "right"):
        if not rows[current_row]:
            return _finish(normalized)
        target_col = current_col - 1 if direction == "left" else current_col + 1
        if not (0 <= target_col < len(rows[current_row])):
            return _finish(normalized)
        other_index = rows[current_row][target_col][0]
        normalized[index], normalized[other_index] = (
            normalized[other_index],
            normalized[index],
        )
        return _finish(normalized)

    # up / down: جابه‌جایی بین ردیف‌ها
    target_row = current_row - 1 if direction == "up" else current_row + 1
    if not (0 <= target_row < len(rows)) or not rows[target_row]:
        return _finish(normalized)
    other_index = rows[target_row][min(current_col, len(rows[target_row]) - 1)][0]
    normalized[index]["row"], normalized[other_index]["row"] = (
        normalized[other_index]["row"],
        normalized[index]["row"],
    )
    return _finish(normalized)


def _finish(
    normalized: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], int]:
    moved = normalize_buttons(normalized)
    new_index = _track_index(moved)
    if new_index < 0:
        new_index = 0
    return moved, new_index


def find_button_row_index(
    buttons: List[Dict[str, Any]],
    index: int,
) -> Tuple[int, int, int]:
    """(شماره ردیف نمایشی از ۱، شمارهٔ ستون از ۱، طول ردیف)."""
    normalized = normalize_buttons(buttons)
    rows = group_buttons_by_row(normalized)
    for row_index, row_items in enumerate(rows, start=1):
        for col_index, (global_index, _) in enumerate(row_items, start=1):
            if global_index == index:
                return row_index, col_index, len(row_items)
    return 0, 0, 0