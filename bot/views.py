"""ساخت متن و کیبورد همهٔ پنل‌های پی‌وی و پیام‌های اطلاع‌رسانی.

همهٔ صفحه‌ها از همین‌جا ساخته می‌شوند تا ظاهر ربات یکدست و تمیز بماند
(الگوی بصری ربات آپلودر: عنوان، جداکننده، آمار، دکمه‌های رنگی).
"""

import html
from typing import Any, Dict, List, Tuple

from telegram import InlineKeyboardMarkup

from .config import config
from .constants import (
    BOT_VERSION,
    BOT_VERSION_DATE,
    MAX_BUTTONS,
    MEDIA_COPY,
    MEDIA_LABELS,
    MEDIA_LINK,
    MEDIA_NONE,
    META_APPROVED,
    META_REJECTED,
    STATUS_CANCELLED,
    STATUS_CONFIRMED,
    STATUS_FAILED,
    STATUS_NEW,
    STATUS_PUBLISHED,
    STATUS_TENTATIVE,
    STATUS_LABELS,
    Msg,
)
from .database import db
from .keyboards import ib
from .services.buttons import (
    STYLE_ICONS,
    STYLE_LABELS,
    TYPE_ICONS,
    TYPE_LABELS,
    deserialize_buttons,
    find_button_row_index,
    group_buttons_by_row,
    normalize_buttons,
)
from .services.sched import days_in_month, month_name_fa
from .utils import fmt_tehran, now_tehran

SEP = "━━━━━━━━━━━━━━━━"

MONTH_NAMES_FA = (
    "ژانویه", "فوریه", "مارس", "آوریل", "مه", "ژوئن",
    "ژوئیه", "اوت", "سپتامبر", "اکتبر", "نوامبر", "دسامبر",
)

META_FIELD_LABELS = {
    "anime_name": "🎬 نام",
    "season": "📺 فصل",
    "part": "🎞 پارت",
    "episodes": "🔢 تعداد قسمت",
    "summary": "📝 خلاصه داستان",
    "score": "⭐ امتیاز",
    "genres": "🏷 ژانر",
    "age_rating": "🔞 رده سنی",
    "release_year": "📅 سال انتشار",
    "release_season": "🌸 فصل انتشار",
    "studio": "🏢 استودیو",
}

META_EDIT_ORDER = (
    "anime_name", "season", "part", "episodes", "score", "genres",
    "age_rating", "release_year", "release_season", "studio", "summary",
)

# فیلدهایی که در کارت متادیتا بولد نمی‌شوند (درخواست صریح مالک: نام و استودیو)
META_PLAIN_FIELDS = ("anime_name", "genres", "studio")

# فیلدهایی که دکمهٔ «ویرایش» ندارند — خلاصه داستان از لینک ربات آپلودر می‌آید
META_NO_EDIT_FIELDS = ("summary",)
META_EDIT_BUTTON_FIELDS = tuple(
    key for key in META_EDIT_ORDER if key not in META_NO_EDIT_FIELDS
)

FILTER_LABELS = {
    "all": "📋 همه",
    "unscheduled": "🆕 بدون زمان",
    "tentative": "⏳ موقت",
    "confirmed": "✅ تأییدشده",
    "published": "📤 منتشرشده",
    "failed": "⚠️ ناموفق",
}


# ---------------------------------------------------------------------------
#  کمکی‌ها
# ---------------------------------------------------------------------------
def esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""))


def post_title(post: Dict[str, Any]) -> str:
    name = (post.get("anime_name") or "").strip() or "بدون نام"
    parts = []
    if post.get("season"):
        parts.append(f"S{post['season']}")
    if post.get("part"):
        parts.append(f"P{post['part']}")
    if parts:
        return f"{name} ({' / '.join(parts)})"
    return name


def _status_badge(status: str) -> str:
    return {
        STATUS_NEW: "🆕",
        STATUS_TENTATIVE: "⏳",
        STATUS_CONFIRMED: "✅",
        "publishing": "📤",
        STATUS_PUBLISHED: "📤",
        STATUS_FAILED: "⚠️",
        STATUS_CANCELLED: "🚫",
    }.get(status, "•")


def _status_text(post: Dict[str, Any]) -> str:
    status = post.get("status") or STATUS_NEW
    label = STATUS_LABELS.get(status, status)
    if status == STATUS_NEW:
        return "🆕 بدون زمان — از «📅 زمان‌بندی» استفاده کن"
    if status == STATUS_TENTATIVE:
        return "⏳ زمان موقت — هنوز تأیید نهایی نشده"
    if status == STATUS_CONFIRMED:
        return "✅ تأیید نهایی شده — در زمان مقرر منتشر می‌شود"
    if status == STATUS_PUBLISHED:
        return "📤 منتشر شده در چنل اصلی"
    if status == STATUS_FAILED:
        return "⚠️ ارسال ناموفق بود — «تلاش مجدد» را بزن"
    if status == STATUS_CANCELLED:
        return "🚫 لغو شده"
    return label


def _when_text(post: Dict[str, Any]) -> str:
    if post.get("tentative_at"):
        return fmt_tehran(post["tentative_at"], with_gregorian=True)
    return "—"


def _meta_lines(post: Dict[str, Any]) -> List[str]:
    lines: List[str] = []
    name = (post.get("anime_name") or "").strip()
    if name:
        lines.append(f"🎬 {esc(name)}")

    parts: List[str] = []
    if post.get("season"):
        parts.append(f"📺 فصل: <b>{esc(post['season'])}</b>")
    if post.get("part"):
        parts.append(f"🎞 پارت: <b>{esc(post['part'])}</b>")
    if post.get("episodes"):
        parts.append(f"🔢 قسمت: <b>{esc(post['episodes'])}</b>")
    if parts:
        lines.append("  |  ".join(parts))

    parts = []
    if post.get("score"):
        parts.append(f"⭐ امتیاز: <b>{esc(post['score'])}</b>")
    if post.get("age_rating"):
        parts.append(f"🔞 رده سنی: <b>{esc(post['age_rating'])}</b>")
    if parts:
        lines.append("  |  ".join(parts))

    if post.get("genres"):
        lines.append(f"🏷 ژانر: {esc(post['genres'])}")

    parts = []
    if post.get("release_year"):
        parts.append(f"📅 سال انتشار: <b>{esc(post['release_year'])}</b>")
    if post.get("release_season"):
        parts.append(f"🌸 فصل انتشار: <b>{esc(post['release_season'])}</b>")
    if parts:
        lines.append("  |  ".join(parts))

    if post.get("studio"):
        lines.append(f"🏢 استودیو: {esc(post['studio'])}")
    return lines


def _meta_pending(meta_status: str) -> bool:
    return meta_status not in (META_APPROVED, META_REJECTED)


def _meta_status_text(post: Dict[str, Any]) -> str:
    status = post.get("meta_status") or ""
    if status == META_APPROVED:
        return "✅ تأیید و ثبت‌شده"
    if status == META_REJECTED:
        return "🚫 ردشده"
    return "⏳ در انتظار تأیید"


def _post_code(post: Dict[str, Any]) -> str:
    code = (post.get("code") or "").strip()
    return code or "—"


def _truncate(text: str, limit: int = 60) -> str:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


# ---------------------------------------------------------------------------
#  پیام پست جدید در پی‌وی
# ---------------------------------------------------------------------------
def build_new_post_view(
    post: Dict[str, Any],
    free_slot_hint: str = "",
) -> Tuple[str, InlineKeyboardMarkup]:
    post_id = int(post["id"])
    lines = [f"🆕 <b>{Msg.NEW_POST_TITLE}</b>", SEP]
    lines.extend(_meta_lines(post) or ["🎬 <b>بدون نام</b>"])

    lines.append("")
    if post.get("tentative_at"):
        lines.append(f"🕐 زمان موقت: <b>{_when_text(post)}</b>")
        lines.append(f"🆔 شناسه: <code>{esc(_post_code(post))}</code>")
        lines.append("⚠️ این زمان «موقت» است؛ تا «تأیید نهایی انتشار» را نزنی چیزی ارسال نمی‌شود.")
    else:
        lines.append(f"🕐 زمان: <b>{Msg.NEW_POST_NO_TIME}</b>")
        lines.append("💡 با «📅 زمان‌بندی» زمان موقت را مشخص کن؛ تا آن موقع زیر پست در چنل تست فقط «•» می‌ماند.")
        if free_slot_hint:
            lines.append(f"⏭ نزدیک‌ترین اسلات آزاد: <b>{esc(free_slot_hint)}</b>")

    rows: List[List[Any]] = []
    if _meta_pending(post.get("meta_status") or ""):
        rows.append(
            [
                ib("✅ تأیید متادیتا", callback_data=f"pxa:{post_id}"),
                ib("✏️ ویرایش", callback_data=f"px:{post_id}"),
            ]
        )

    if post.get("tentative_at"):
        rows.append(
            [
                ib("📅 تغییر زمان", callback_data=f"ps:{post_id}"),
                ib("🗂 مدیریت پست", callback_data=f"pd:{post_id}"),
            ]
        )
        rows.append(
            [ib("✅ تأیید نهایی انتشار", callback_data=f"pcf:{post_id}")]
        )
    else:
        rows.append(
            [
                ib("📅 زمان‌بندی", callback_data=f"ps:{post_id}"),
                ib("🗂 مدیریت پست", callback_data=f"pd:{post_id}"),
            ]
        )

    return "\n".join(lines), InlineKeyboardMarkup(rows)


# ---------------------------------------------------------------------------
#  لیست پست‌ها
# ---------------------------------------------------------------------------
def build_posts_list_view(
    posts: List[Dict[str, Any]],
    page: int,
    total: int,
    status_filter: str = "all",
    page_size: int = 5,
) -> Tuple[str, InlineKeyboardMarkup]:
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = max(0, min(page, total_pages - 1))

    lines = [f"🗂 <b>{Msg.POSTS_TITLE}</b>", SEP]
    counts = db.count_by_status()
    lines.append(
        f"⏳ موقت: <b>{counts.get(STATUS_TENTATIVE, 0)}</b>"
        f"  |  ✅ تأییدشده: <b>{counts.get(STATUS_CONFIRMED, 0)}</b>"
        f"  |  🆕 بدون زمان: <b>{counts.get(STATUS_NEW, 0)}</b>"
    )
    lines.append(f"📊 فیلتر: {FILTER_LABELS.get(status_filter, status_filter)} — {total} پست")
    lines.append(SEP)

    rows: List[List[Any]] = []
    if not posts:
        lines.append(Msg.POSTS_EMPTY)
    else:
        for index, post in enumerate(posts, start=page * page_size + 1):
            badge = _status_badge(post.get("status") or "")
            code = _post_code(post)
            title = _truncate(post_title(post), 42)
            when = post.get("slot_time") or "--:--"
            lines.append(f"{index}. {badge} <code>{esc(code)}</code> — {esc(title)}")
            lines.append(f"     🕐 {esc(when)}  |  {esc(_when_text(post))}")
            label = f"{badge} {code} {title}"
            rows.append(
                [
                    ib(
                        _truncate(label, 60),
                        callback_data=f"pd:{int(post['id'])}",
                    )
                ]
            )

    # فیلترها
    filter_row_1 = [
        ib("📋 همه", callback_data=f"pl:all:{page}"),
        ib("🆕 بدون زمان", callback_data=f"pl:unscheduled:{page}"),
        ib("⏳ موقت", callback_data=f"pl:tentative:{page}"),
    ]
    filter_row_2 = [
        ib("✅ تأییدشده", callback_data=f"pl:confirmed:{page}"),
        ib("📤 منتشرشده", callback_data=f"pl:published:{page}"),
        ib("⚠️ ناموفق", callback_data=f"pl:failed:{page}"),
    ]
    rows.append(filter_row_1)
    rows.append(filter_row_2)

    # صفحه‌بندی
    nav_row: List[Any] = []
    if page > 0:
        nav_row.append(
            ib("◀️ قبلی", callback_data=f"pl:{status_filter}:{page - 1}")
        )
    nav_row.append(
        ib(f"🔄 {page + 1}/{total_pages}", callback_data=f"pl:{status_filter}:{page}", style="primary")
    )
    if page < total_pages - 1:
        nav_row.append(
            ib("بعدی ▶️", callback_data=f"pl:{status_filter}:{page + 1}")
        )
    rows.append(nav_row)

    rows.append([ib("➕ ثبت دستی پست", callback_data="padd")])
    rows.append([ib("🔙 بازگشت به منوی اصلی", callback_data="pmain")])

    return "\n".join(lines), InlineKeyboardMarkup(rows)


# ---------------------------------------------------------------------------
#  جزئیات پست
# ---------------------------------------------------------------------------
def build_post_detail_view(post: Dict[str, Any]) -> Tuple[str, InlineKeyboardMarkup]:
    post_id = int(post["id"])
    buttons = deserialize_buttons(post.get("buttons_json"))
    media_type = post.get("media_type") or MEDIA_COPY
    photo_url = post.get("photo_url") or ""

    lines = [f"📄 <b>{Msg.POST_DETAIL_TITLE}</b>", SEP]
    lines.append(f"🆔 شناسه: <code>{esc(_post_code(post))}</code>")
    lines.extend(_meta_lines(post) or ["🎬 <b>بدون نام</b>"])

    lines.append("")
    lines.append(f"🕐 زمان موقت: <b>{_when_text(post)}</b>")
    lines.append(f"📌 وضعیت: {_status_text(post)}")
    lines.append(f"🔘 دکمه‌ها: <b>{len(buttons)}</b> از {MAX_BUTTONS}")
    media_label = MEDIA_LABELS.get(media_type, media_type)
    if media_type == MEDIA_LINK and photo_url:
        media_label += f"\n🔗 {esc(photo_url)}"
    lines.append(f"🖼 حالت رسانه: {media_label}")
    lines.append(f"📋 متادیتا: {_meta_status_text(post)}")

    if post.get("published_at"):
        lines.append(f"📤 انتشار: {fmt_tehran(post.get('published_at'), with_gregorian=True)}")

    rows: List[List[Any]] = []

    status = post.get("status") or ""
    if status == STATUS_TENTATIVE:
        rows.append(
            [
                ib("✅ تأیید نهایی انتشار", callback_data=f"pcf:{post_id}"),
                ib("📅 تغییر زمان", callback_data=f"ps:{post_id}"),
            ]
        )
    elif status == STATUS_NEW:
        rows.append([ib("📅 زمان‌بندی", callback_data=f"ps:{post_id}")])
    elif status == STATUS_FAILED:
        rows.append([ib("🔄 تلاش مجدد انتشار", callback_data=f"pr:{post_id}")])

    rows.append(
        [
            ib("🔘 دکمه‌ها", callback_data=f"pb:{post_id}"),
            ib("🖼 عکس / پیش‌نمایش", callback_data=f"pi:{post_id}"),
        ]
    )
    rows.append(
        [
            ib("📋 متادیتا", callback_data=f"px:{post_id}"),
            ib("🗑 حذف پست", callback_data=f"pdel:{post_id}", style="danger"),
        ]
    )
    rows.append(
        [
            ib("🔙 بازگشت به لیست", callback_data="pl:all:0"),
            ib("منوی اصلی", callback_data="pmain"),
        ]
    )

    return "\n".join(lines), InlineKeyboardMarkup(rows)


# ---------------------------------------------------------------------------
#  متادیتا
# ---------------------------------------------------------------------------
def build_meta_view(post: Dict[str, Any], edit_mode: bool = False) -> Tuple[str, InlineKeyboardMarkup]:
    post_id = int(post["id"])
    lines = [f"<b>{Msg.META_TITLE}</b>", SEP]

    meta_values = {
        key: (post.get(key) or "") for key in META_EDIT_ORDER
    }
    filled = sum(1 for value in meta_values.values() if str(value).strip())

    if not filled:
        lines.append(Msg.META_NONE)
    else:
        for key in META_EDIT_ORDER:
            value = str(meta_values.get(key) or "").strip()
            if not value:
                continue
            label = META_FIELD_LABELS.get(key, key)
            if key == "summary":
                lines.append(f"{label}:")
                lines.append(f"<blockquote>{esc(value)}</blockquote>")
            elif key in META_PLAIN_FIELDS:
                # نام انیمه، استودیو و ژانر بولد نمیشوند (درخواست مالک)
                lines.append(f"{label}: {esc(value)}")
            else:
                lines.append(f"{label}: <b>{esc(value)}</b>")

    lines.append("")
    lines.append(f"📌 وضعیت: {_meta_status_text(post)}")
    existing = db.get_meta(
        post.get("anime_name") or "",
        post.get("season") or "",
        post.get("part") or "",
    )
    if existing and _meta_pending(post.get("meta_status") or ""):
        lines.append(Msg.META_ALREADY_EXISTS)
    if not edit_mode:
        lines.append("")
        lines.append(f"💡 {Msg.META_CARD_HINT}")

    rows: List[List[Any]] = []
    if edit_mode:
        field_rows: List[List[Any]] = []
        current: List[Any] = []
        for key in META_EDIT_BUTTON_FIELDS:
            current.append(
                ib(
                    META_FIELD_LABELS.get(key, key),
                    callback_data=f"pxe:{post_id}:{key}",
                    style="primary",
                )
            )
            if len(current) == 3:
                field_rows.append(current)
                current = []
        if current:
            field_rows.append(current)
        rows.extend(field_rows)
        rows.append([ib("🔙 بازگشت", callback_data=f"px:{post_id}")])
    else:
        if _meta_pending(post.get("meta_status") or ""):
            rows.append(
                [
                    ib("✅ تأیید و ثبت", callback_data=f"pxa:{post_id}"),
                    ib("✏️ ویرایش", callback_data=f"pxf:{post_id}"),
                ]
            )
            rows.append([ib("❌ رد متادیتا", callback_data=f"pxr:{post_id}", style="danger")])
        else:
            rows.append([ib("✏️ ویرایش", callback_data=f"pxf:{post_id}")])
        rows.append([ib("🔙 بازگشت به پست", callback_data=f"pd:{post_id}")])

    return "\n".join(lines), InlineKeyboardMarkup(rows)


# ---------------------------------------------------------------------------
#  زمان‌بندی
# ---------------------------------------------------------------------------
def _draft_text(draft: Dict[str, int]) -> str:
    date_part = f"{int(draft['year']):04d}/{int(draft['month']):02d}/{int(draft['day']):02d}"
    time_part = f"{int(draft['hour']):02d}:{int(draft['minute']):02d}"
    return f"{_to_fa(date_part)} — {_to_fa(time_part)}"


def _to_fa(value: str) -> str:
    table = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    return str(value).translate(table)


def _sched_state(text: str, empty: str) -> str:
    """نمایش یک زمان ثبت‌شده (یا «ثبت نشده») در پنل زمان‌بندی."""
    if not text:
        return f"<b>{empty}</b>"
    return f"<code>{text}</code>"


def build_schedule_panel_view(
    post: Dict[str, Any],
    draft: Dict[str, int],
    *,
    existing_iso: str = "",
    message: str = "",
) -> Tuple[str, InlineKeyboardMarkup]:
    """پنل اصلی زمان‌بندی (به سبک POPIC): یک پیام با دکمه‌های ماه/روز/سال/ساعت/دقیقه."""
    post_id = int(post["id"])
    now = now_tehran()
    now_text = (
        f"{_to_fa(f'{now.year:04d}')}/{_to_fa(f'{now.month:02d}')}/{_to_fa(f'{now.day:02d}')}"
        f" — {_to_fa(f'{now.hour:02d}')}:{_to_fa(f'{now.minute:02d}')}"
    )
    tentative = fmt_tehran(existing_iso) if existing_iso else ""
    confirmed_iso = post.get("confirmed_at") or ""
    final = fmt_tehran(confirmed_iso) if confirmed_iso else ""

    lines = [
        f"<b>{Msg.SCHED_TITLE}</b>",
        SEP,
        f"🎬 {esc(post_title(post))}",
        "",
        f"🕐 زمان فعلی (تهران): <code>{now_text}</code>",
        f"📅 زمان انتخابی: <b>{_draft_text(draft)}</b>",
        "",
        f"📌 زمان‌بندی موقت: {_sched_state(tentative, 'ثبت نشده')}",
        f"🏁 زمان‌بندی نهایی: {_sched_state(final, 'ثبت نشده')}",
    ]
    if message:
        lines.extend(["", message])
    lines.extend(
        [
            "",
            "روی هر دکمه بزن تا مقدار آن را عوض کنی؛ پیش‌فرض «همین الان» است.",
            "💡 «زمان‌بندی موقت» فقط زمان را ثبت می‌کند؛ «زمان‌بندی نهایی» همان را تأیید هم می‌کند.",
        ]
    )

    rows: List[List[Any]] = [
        [
            ib("📅 ماه", callback_data=f"psm:{post_id}"),
            ib("📆 روز", callback_data=f"psd:{post_id}"),
            ib("📅 سال", callback_data=f"psy:{post_id}"),
        ],
        [
            ib("🕐 ساعت", callback_data=f"psh:{post_id}"),
            ib("🕛 دقیقه", callback_data=f"psn:{post_id}"),
            ib("✏️ دقیقه دلخواه", callback_data=f"psu:{post_id}"),
        ],
        [
            ib("📌 زمان‌بندی موقت", callback_data=f"psa:{post_id}", style="success"),
            ib("🏁 زمان‌بندی نهایی", callback_data=f"psb:{post_id}", style="success"),
        ],
        [
            ib("🗑 پاک کردن زمان‌بندی", callback_data=f"psc:{post_id}", style="danger"),
            ib("🔙 بازگشت", callback_data=f"pd:{post_id}"),
        ],
    ]
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_schedule_month_view(
    post: Dict[str, Any],
    draft: Dict[str, int],
) -> Tuple[str, InlineKeyboardMarkup]:
    post_id = int(post["id"])
    lines = [
        "📅 <b>انتخاب ماه</b>",
        SEP,
        f"🎬 {esc(post_title(post))}",
        "",
        f"🗓 ماه انتخابی: <b>{month_name_fa(draft['month'])} ({_to_fa(draft['month'])})</b>",
        "روی ماه موردنظر بزن:",
    ]
    rows: List[List[Any]] = []
    current: List[Any] = []
    for month in range(1, 13):
        mark = "✓ " if month == int(draft["month"]) else ""
        current.append(
            ib(
                f"{mark}{month_name_fa(month)}",
                callback_data=f"psm:{post_id}:{month}",
                style="primary",
            )
        )
        if len(current) == 4:
            rows.append(current)
            current = []
    if current:
        rows.append(current)
    rows.append([ib("🔙 بازگشت", callback_data=f"ps:{post_id}")])
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_schedule_hour_view(
    post: Dict[str, Any],
    draft: Dict[str, int],
) -> Tuple[str, InlineKeyboardMarkup]:
    post_id = int(post["id"])
    lines = [
        "🕐 <b>انتخاب ساعت (تهران)</b>",
        SEP,
        f"🎬 {esc(post_title(post))}",
        "",
        f"📅 {_draft_text(draft)}",
        "ساعت را انتخاب کن:",
    ]
    rows: List[List[Any]] = []
    current: List[Any] = []
    for hour in range(24):
        mark = "✓ " if hour == int(draft["hour"]) else ""
        current.append(
            ib(
                f"{mark}{hour:02d}",
                callback_data=f"psh:{post_id}:{hour}",
                style="primary",
            )
        )
        if len(current) == 6:
            rows.append(current)
            current = []
    if current:
        rows.append(current)
    rows.append([ib("🔙 بازگشت", callback_data=f"ps:{post_id}")])
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_schedule_minute_view(
    post: Dict[str, Any],
    draft: Dict[str, int],
) -> Tuple[str, InlineKeyboardMarkup]:
    post_id = int(post["id"])
    lines = [
        "🕛 <b>انتخاب دقیقه</b>",
        SEP,
        f"🎬 {esc(post_title(post))}",
        "",
        f"📅 {_draft_text(draft)}",
        Msg.SCHED_MINUTE_PROMPT,
    ]
    row: List[Any] = []
    for minute in (0, 15, 30, 45):
        mark = "✓ " if minute == int(draft["minute"]) else ""
        row.append(
            ib(
                f"{mark}{minute:02d}",
                callback_data=f"psn:{post_id}:{minute}",
                style="primary",
            )
        )
    rows = [row, [ib("🔙 بازگشت", callback_data=f"ps:{post_id}")]]
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_schedule_prompt_view(
    post: Dict[str, Any],
    draft: Dict[str, int],
    kind: str,
) -> Tuple[str, InlineKeyboardMarkup]:
    """صفحهٔ ورودی عددی (روز / سال / دقیقه دلخواه) داخل همان پیام پنل."""
    if kind == "day":
        max_days = days_in_month(draft["year"], draft["month"])
        text = (
            f"📆 <b>روز را وارد کن</b>\n\n"
            f"🗓 {month_name_fa(draft['month'])} {_to_fa(draft['year'])} — حداکثر {_to_fa(max_days)} روز\n"
            f"عدد روز (۱ تا {_to_fa(max_days)}) را بفرست:"
        )
    elif kind == "year":
        now = now_tehran()
        text = (
            f"📅 <b>سال را وارد کن</b>\n\n"
            f"سال میلادی (از {_to_fa(now.year)} تا ۲۱۰۰) را بفرست:"
        )
    else:
        text = Msg.SCHED_MINUTE_PROMPT
    rows = [[ib("❌ انصراف", callback_data="flow:cancel", style="danger")]]
    return text, InlineKeyboardMarkup(rows)


# ---------------------------------------------------------------------------
#  دکمه‌ها
# ---------------------------------------------------------------------------
def _btn_key(item: Dict[str, Any], index: int) -> str:
    """کلید دکمه در callback: شناسهٔ پایدار (uid) اگر موجود باشد، وگرنه ایندکس."""
    uid = str(item.get("uid") or "").strip()
    return uid if uid else str(index)


def build_buttons_view(post: Dict[str, Any]) -> Tuple[str, InlineKeyboardMarkup]:
    """پنل دکمه‌ها (به سبک POPIC): چیدمان دکمه‌ها دقیقاً مثل خود پست نمایش داده می‌شود."""
    post_id = int(post["id"])
    buttons = normalize_buttons(deserialize_buttons(post.get("buttons_json")))

    lines = [f"<b>{Msg.BTN_TITLE}</b>", SEP]
    lines.append(f"🎬 {esc(post_title(post))}")
    lines.append("")
    lines.append(f"• تعداد دکمه‌ها: <b>{len(buttons)} از {MAX_BUTTONS}</b>")

    if not buttons:
        lines.append("")
        lines.append(Msg.BTN_EMPTY)
        lines.append("با «➕ افزودن دکمه» دکمهٔ لینک‌دار، پاپ‌آپ یا کپی متن بساز.")
    else:
        rows_layout = group_buttons_by_row(buttons)
        lines.append(f"• تعداد ردیف‌ها: <b>{len(rows_layout)}</b>")
        lines.append("")
        lines.append("📐 <b>چیدمان فعلی:</b>")
        for row_index, row_items in enumerate(rows_layout, start=1):
            chips = []
            for _, item in row_items:
                style_icon = STYLE_ICONS.get(item.get("style"), "⚪")
                type_icon = TYPE_ICONS.get(item.get("type"), "🔗")
                chips.append(f"[{style_icon} {type_icon} {esc(item['text'])}]")
            lines.append(f"ردیف {row_index}: " + "  ".join(chips))
        lines.append("")
        lines.append("💡 روی هر دکمه بزن تا رنگ، جایگاه، متن یا مقدار آن را تنظیم کنی.")

    rows: List[List[Any]] = []
    for row_items in group_buttons_by_row(buttons):
        keyboard_row: List[Any] = []
        for index, item in row_items:
            style_icon = STYLE_ICONS.get(item.get("style"), "⚪")
            type_icon = TYPE_ICONS.get(item.get("type"), "🔗")
            label = item["text"]
            if len(label) > 18:
                label = label[:17] + "…"
            keyboard_row.append(
                ib(
                    f"{style_icon}{type_icon} {label}",
                    callback_data=f"pbi:{post_id}:{_btn_key(item, index)}",
                    style=item.get("style"),
                )
            )
        rows.append(keyboard_row)

    rows.append([ib("➕ افزودن دکمه", callback_data=f"pbt:{post_id}", style="success")])
    rows.append([ib("🔙 بازگشت", callback_data=f"pd:{post_id}")])
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_button_type_view(post: Dict[str, Any]) -> Tuple[str, InlineKeyboardMarkup]:
    post_id = int(post["id"])
    lines = [
        "🔘 <b>نوع دکمه جدید</b>",
        SEP,
        f"🎬 {esc(post_title(post))}",
        "",
        Msg.BTN_TYPE_PROMPT,
    ]
    rows = [
        [ib("🔗 لینک‌دار (URL)", callback_data=f"pbt:{post_id}:url", style="primary")],
        [ib("💬 پاپ‌آپ (نمایشی)", callback_data=f"pbt:{post_id}:popup", style="primary")],
        [ib("📋 کپی متن", callback_data=f"pbt:{post_id}:copy", style="primary")],
        [ib("🔙 بازگشت", callback_data=f"pb:{post_id}")],
    ]
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_button_inspector_view(
    post: Dict[str, Any], index: int
) -> Tuple[str, InlineKeyboardMarkup]:
    post_id = int(post["id"])
    buttons = normalize_buttons(deserialize_buttons(post.get("buttons_json")))

    if not (0 <= index < len(buttons)):
        return build_buttons_view(post)

    item = buttons[index]
    row_num, col_num, row_len = find_button_row_index(buttons, index)
    btn_type = item.get("type", "url")

    lines = [
        f"🎛 <b>دکمه {index + 1}</b> — {TYPE_LABELS.get(btn_type, btn_type)}",
        SEP,
        f"🏷 متن: <b>{esc(item['text'])}</b>",
    ]

    if btn_type == "url":
        lines.append(f"🔗 لینک: {esc(item.get('url') or '')}")
    elif btn_type == "popup":
        lines.append(f"💬 پاپ‌آپ: «{esc(item.get('popup_text') or '')}»")
    elif btn_type == "copy":
        lines.append(f"📋 متن کپی: «{esc(item.get('copy_text') or '')}»")

    lines.append(f"🎨 رنگ: {STYLE_LABELS.get(item.get('style'), '—')}")
    lines.append(f"📐 جایگاه: ردیف {row_num} — ستون {col_num} از {row_len}")
    lines.append("")
    lines.append("از گزینه‌های زیر رنگ، جایگاه یا محتوای این دکمه را عوض کن:")

    key = _btn_key(item, index)
    current_style = item.get("style")
    color_row: List[Any] = []
    for token, style_value, label in (
        ("none", None, "⚪ شفاف"),
        ("primary", "primary", "🔵 آبی"),
        ("success", "success", "🟢 سبز"),
        ("danger", "danger", "🔴 قرمز"),
    ):
        mark = "✓ " if current_style == style_value else ""
        color_row.append(
            ib(
                f"{mark}{label}",
                callback_data=f"pbs:{post_id}:{key}:{token}",
                style=style_value,
            )
        )

    move_row: List[Any] = [
        ib("⬆️ ردیف بالا", callback_data=f"pbm:{post_id}:{key}:up"),
        ib("⬇️ ردیف پایین", callback_data=f"pbm:{post_id}:{key}:down"),
        ib("⬅️ چپ", callback_data=f"pbm:{post_id}:{key}:left"),
        ib("➡️ راست", callback_data=f"pbm:{post_id}:{key}:right"),
    ]
    if row_len > 1:
        move_row.append(ib("➖ ردیف جدا", callback_data=f"pbm:{post_id}:{key}:new_row"))

    rows: List[List[Any]] = [
        color_row,
        move_row,
        [
            ib("✏️ تغییر متن", callback_data=f"pbe:{post_id}:{key}"),
            ib("🔀 تغییر مقدار", callback_data=f"pbv:{post_id}:{key}"),
        ],
        [
            ib("🗑 حذف دکمه", callback_data=f"pbd:{post_id}:{key}", style="danger"),
            ib("🔙 بازگشت", callback_data=f"pb:{post_id}"),
        ],
    ]
    return "\n".join(lines), InlineKeyboardMarkup(rows)


# ---------------------------------------------------------------------------
#  عکس / پیش‌نمایش
# ---------------------------------------------------------------------------
def build_image_view(post: Dict[str, Any]) -> Tuple[str, InlineKeyboardMarkup]:
    """پنل عکس/پیش‌نمایش (به سبک POPIC): کپی از چنل تست، آپلود عکس، لینک، بدون عکس."""
    post_id = int(post["id"])
    media_type = post.get("media_type") or MEDIA_COPY
    photo_url = post.get("photo_url") or ""
    has_photo = bool((post.get("photo_file_id") or "").strip())

    lines = [f"<b>{Msg.IMG_TITLE}</b>", SEP]
    lines.append(f"🎬 {esc(post_title(post))}")
    lines.append("")
    lines.append(f"حالت فعلی: <b>{MEDIA_LABELS.get(media_type, media_type)}</b>")
    if photo_url:
        lines.append(f"🔗 لینک عکس: {esc(photo_url)}")
    if has_photo:
        lines.append("📷 عکس آپلودشده: <b>موجود</b>")
    lines.append("")
    lines.append("• 📋 <b>کپی از چنل تست</b>: پیام چنل تست در لحظهٔ انتشار کپی می‌شود")
    lines.append("• 📷 <b>آپلود عکس</b>: عکس را همین‌جا در پی‌وی بفرست (کپشن تا ۱۰۲۴ کاراکتر)")
    lines.append("• 🔗 <b>لینک عکس</b>: پیش‌نمایش عکس از لینک کانال عمومی")
    lines.append("• 🚫 <b>بدون عکس</b>: متن ساده بدون پیش‌نمایش")

    rows: List[List[Any]] = [
        [
            ib("📋 کپی از چنل تست", callback_data=f"pim:{post_id}:{MEDIA_COPY}"),
            ib("📷 آپلود عکس", callback_data=f"pia:{post_id}:photo"),
        ],
        [
            ib("🔗 لینک عکس", callback_data=f"pia:{post_id}:link"),
            ib("🚫 بدون عکس", callback_data=f"pim:{post_id}:{MEDIA_NONE}"),
        ],
        [ib("🔙 بازگشت", callback_data=f"pd:{post_id}")],
    ]
    return "\n".join(lines), InlineKeyboardMarkup(rows)


# ---------------------------------------------------------------------------
#  پنل تنظیمات
# ---------------------------------------------------------------------------
def _channel_line(role: str) -> str:
    channel = db.get_channel(role)
    label = {
        "test": "📥 چنل تست",
        "main": "📤 چنل اصلی",
        "photo": "🖼 چنل عکس",
    }[role]
    if not channel:
        return f"{label}: تنظیم نشده"
    chat_id = int(channel.get("chat_id") or 0)
    title = channel.get("title") or ""
    username = channel.get("username") or ""
    parts = []
    if title:
        parts.append(f"«{title}»")
    parts.append(str(chat_id) if chat_id else username)
    if username and chat_id:
        parts.append(f"@{username.lstrip('@')}")
    return f"{label}: " + " ".join(parts)


def _on_off(value: bool) -> str:
    return "روشن ✅" if value else "خاموش ❌"


def build_settings_view() -> Tuple[str, InlineKeyboardMarkup]:
    lines = [f"⚙️ <b>{Msg.SETTINGS_TITLE}</b>", SEP]
    lines.append(f"👑 مالک: <code>{config.OWNER_ID}</code>")
    admins = db.list_admins()
    lines.append(f"👨‍💼 ادمین‌ها: {len(admins)} نفر (به‌علاوه مالک)")
    lines.append(_channel_line("test"))
    lines.append(_channel_line("main"))
    lines.append(_channel_line("photo"))
    lines.append(f"⏰ اسلات‌های پیش‌فرض: <b>{esc(', '.join(config.DEFAULT_SLOTS))}</b>")
    lines.append(f"✍️ ویرایش خودکار پست: {_on_off(config.AUTO_FORMAT)}")
    lines.append(f"📋 استخراج خودکار متادیتا: {_on_off(config.AUTO_METADATA)}")
    lines.append(f"🔌 API: <code>{esc(config.api_local_url)}</code>")
    lines.append(f"🧩 نسخه: {BOT_VERSION} ({BOT_VERSION_DATE})")

    rows = [
        [
            ib("👨‍💼 ادمین‌ها", callback_data="st:admins"),
            ib("📢 کانال‌ها", callback_data="st:channels"),
        ],
        [
            ib("⏰ اسلات‌های پیش‌فرض", callback_data="st:slots"),
            ib("🔘 تاگل‌ها", callback_data="st:toggles"),
        ],
        [
            ib("🔌 API", callback_data="st:api"),
            ib("💾 بکاپ", callback_data="st:backup"),
        ],
        [ib("🔙 بستن تنظیمات", callback_data="st:close")],
    ]
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_settings_admins_view() -> Tuple[str, InlineKeyboardMarkup]:
    admins = db.list_admins()
    lines = ["👨‍💼 <b>ادمین‌ها</b>", SEP]
    lines.append(f"👑 مالک: <code>{config.OWNER_ID}</code> (همیشه دسترسی دارد)")
    if not admins:
        lines.append("")
        lines.append("هنوز ادمینی اضافه نشده است.")
    else:
        for admin in admins:
            name = admin.get("name") or admin.get("username") or "—"
            lines.append(f"• <code>{admin['user_id']}</code> — {esc(name)}")

    rows: List[List[Any]] = []
    for admin in admins:
        rows.append(
            [
                ib(
                    f"🗑 {admin['user_id']}",
                    callback_data=f"st:adm_del:{admin['user_id']}",
                    style="danger",
                )
            ]
        )
    rows.append([ib("➕ افزودن ادمین", callback_data="st:adm_add")])
    rows.append([ib("🔙 بازگشت", callback_data="st:panel")])
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_settings_channels_view() -> Tuple[str, InlineKeyboardMarkup]:
    lines = ["📢 <b>کانال‌ها</b>", SEP]
    for role in ("test", "main", "photo"):
        lines.append(_channel_line(role))
        lines.append("")

    rows: List[List[Any]] = []
    for role, label in (
        ("test", "📥 چنل تست"),
        ("main", "📤 چنل اصلی"),
        ("photo", "🖼 چنل عکس"),
    ):
        channel = db.get_channel(role)
        row: List[Any] = [
            ib(f"✏️ {label}", callback_data=f"st:ch_set:{role}"),
        ]
        if channel:
            row.append(
                ib(
                    f"🗑 حذف {label}",
                    callback_data=f"st:ch_del:{role}",
                    style="danger",
                )
            )
        rows.append(row)

    rows.append([ib("🔙 بازگشت", callback_data="st:panel")])
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_settings_toggles_view() -> Tuple[str, InlineKeyboardMarkup]:
    lines = ["🔘 <b>تگل‌ها</b>", SEP]
    lines.append(
        "تگلهای این بخش ظاهر و رفتار ویرایش خودکار پستها را کنترل میکنند."
    )
    lines.append("")
    lines.append(
        f"✍️ ویرایش خودکار پست: {_on_off(config.AUTO_FORMAT)}\n"
        "بولد کردن اعداد فیلدها، بولد رده سنی/امتیاز/سال و نقل‌قول خلاصه و هشدارها."
    )
    lines.append("")
    lines.append(
        f"📋 استخراج خودکار متادیتا: {_on_off(config.AUTO_METADATA)}\n"
        "نمایش خلاصهٔ اطلاعات استخراج‌شده در پی‌وی و دکمهٔ تأیید."
    )

    rows = [
        [
            ib(
                "✍️ ویرایش خودکار",
                callback_data="st:tg:auto_format",
            ),
        ],
        [
            ib(
                "📋 متادیتا خودکار",
                callback_data="st:tg:auto_metadata",
            )
        ],
        [ib("🔙 بازگشت", callback_data="st:panel")],
    ]
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_settings_slots_view() -> Tuple[str, InlineKeyboardMarkup]:
    lines = ["⏰ <b>اسلات‌های پیش‌فرض</b>", SEP]
    lines.append("این اسلات‌ها برای انتساب خودکار زمان موقت استفاده می‌شوند:")
    lines.append("")
    lines.append(f"<code>{esc(', '.join(config.DEFAULT_SLOTS))}</code>")
    lines.append("")
    lines.append("برای تغییر، دکمهٔ زیر را بزن و لیست جدید را بفرست.")

    rows = [
        [ib("✏️ ویرایش اسلات‌ها", callback_data="st:slots_edit")],
        [ib("🔙 بازگشت", callback_data="st:panel")],
    ]
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_settings_api_view() -> Tuple[str, InlineKeyboardMarkup]:
    lines = ["🔌 <b>API فقط‌خواندنی</b>", SEP]
    lines.append(f"آدرس: <code>{esc(config.api_local_url)}</code>")
    lines.append(f"دیتابیس: <code>{esc(config.api_database_path)}</code>")
    lines.append("")
    lines.append("<b>نحوهٔ استفاده:</b>")
    lines.append("۱) سرور API را جدا اجرا کن:")
    lines.append("<code>python3 -m bot.api.cli serve</code>")
    lines.append("۲) توکن بساز:")
    lines.append("<code>python3 -m bot.api.cli token-create --label uploader</code>")
    lines.append("")
    lines.append("ربات آپلودر با هدر زیر درخواست می‌دهد:")
    lines.append("<code>Authorization: Bearer &lt;توکن&gt;</code>")
    lines.append("")
    lines.append("<b>مسیرها:</b>")
    lines.append("• <code>GET /v1/health</code>")
    lines.append("• <code>GET /v1/meta?anime=...&amp;season=...&amp;part=...</code>")
    lines.append("• <code>GET /v1/meta/list?query=...&amp;limit=...&amp;offset=...</code>")
    lines.append("• <code>GET /v1/posts/&lt;code&gt;</code>")

    rows = [
        [ib("🔑 ساخت توکن تازه", callback_data="st:api_token")],
        [ib("🔙 بازگشت", callback_data="st:panel")],
    ]
    return "\n".join(lines), InlineKeyboardMarkup(rows)

# ---------------------------------------------------------------------------
#  صفحه‌های تأیید و نتیجهٔ زمان‌بندی
# ---------------------------------------------------------------------------
def build_schedule_done_view(post: Dict[str, Any]) -> Tuple[str, InlineKeyboardMarkup]:
    """نتیجهٔ ثبت زمانبندی: موقت یا نهایی (هر دو در همان پیام پنل نمایش داده می‌شوند)."""
    post_id = int(post["id"])
    confirmed = bool(post.get("confirmed_at")) and post.get("status") != "tentative"
    if confirmed:
        title = "🏁 زمانبندی نهایی ثبت شد"
        note = (
            "پست در زمان مقرر در چنل اصلی منتشر می‌شود. "
            "تا آن لحظه می‌توانی زمان، دکمه‌ها و عکس را تغییر دهی."
        )
        rows = [
            [
                ib("📅 تغییر زمان", callback_data=f"ps:{post_id}"),
                ib("🗂 مدیریت پست", callback_data=f"pd:{post_id}"),
            ],
        ]
    else:
        title = "📌 زمانبندی موقت ثبت شد"
        note = (
            "⚠️ این زمان «موقت» است؛ تا «تأیید نهایی انتشار» را نزنی پستی در چنل اصلی ارسال نمی‌شود."
        )
        rows = [
            [ib("✅ تأیید نهایی انتشار", callback_data=f"pcf:{post_id}")],
            [
                ib("📅 تغییر زمان", callback_data=f"ps:{post_id}"),
                ib("🗂 مدیریت پست", callback_data=f"pd:{post_id}"),
            ],
        ]
    lines = [
        f"✅ <b>{title}</b>",
        SEP,
        f"🎬 {esc(post_title(post))}",
        f"🕐 زمان: <b>{_when_text(post)}</b>",
        f"🆔 شناسه: <code>{esc(_post_code(post))}</code>",
        "",
        note,
    ]
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_confirm_publish_view(post: Dict[str, Any]) -> Tuple[str, InlineKeyboardMarkup]:
    post_id = int(post["id"])
    lines = [
        "✅ <b>تأیید نهایی انتشار</b>",
        SEP,
        f"🎬 {esc(post_title(post))}",
        f"🕐 زمان انتشار: <b>{_when_text(post)}</b>",
        f"🆔 شناسه: <code>{esc(_post_code(post))}</code>",
        "",
        "در زمان مقرر، آخرین نسخهٔ پیام چنل تست (با بولد، نقل‌قول، لینک و دکمه‌ها) در چنل اصلی منتشر می‌شود.",
        "",
        "مطمئنی؟",
    ]
    rows = [
        [
            ib("✅ بله، تأیید نهایی کن", callback_data=f"pcfy:{post_id}"),
            ib("❌ انصراف", callback_data=f"pcfn:{post_id}"),
        ]
    ]
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_cancel_confirm_view(post: Dict[str, Any]) -> Tuple[str, InlineKeyboardMarkup]:
    post_id = int(post["id"])
    lines = [
        "🚫 <b>لغو پست</b>",
        SEP,
        f"🎬 {esc(post_title(post))}",
        f"🆔 شناسه: <code>{esc(_post_code(post))}</code>",
        "",
        "این پست از صف انتشار خارج می‌شود و دیگر ارسال نخواهد شد. ادامه می‌دهی؟",
    ]
    rows = [
        [
            ib("✅ بله، لغو کن", callback_data=f"pcxy:{post_id}", style="danger"),
            ib("❌ نه، منصرف شدم", callback_data=f"pcxn:{post_id}"),
        ]
    ]
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def build_delete_confirm_view(post: Dict[str, Any]) -> Tuple[str, InlineKeyboardMarkup]:
    post_id = int(post["id"])
    lines = [
        "🗑 <b>حذف پست</b>",
        SEP,
        f"🎬 {esc(post_title(post))}",
        f"🆔 شناسه: <code>{esc(_post_code(post))}</code>",
        "",
        "این پست کاملاً از دیتابیس ربات حذف می‌شود (پیام چنل تست دست‌نخورده می‌ماند). ادامه می‌دهی؟",
    ]
    rows = [
        [
            ib("✅ بله، حذف کن", callback_data=f"pdely:{post_id}", style="danger"),
            ib("❌ نه، منصرف شدم", callback_data=f"pdeln:{post_id}"),
        ]
    ]
    return "\n".join(lines), InlineKeyboardMarkup(rows)
