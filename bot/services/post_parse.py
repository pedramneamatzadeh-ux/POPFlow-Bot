"""استخراج متادیتای انیمه از متن پست (بدون هیچ منبع بیرونی).

همهٔ اطلاعات از روی خود پست برداشته می‌شوند؛ اگر فیلدی در پست نباشد،
مقدارش خالی برمی‌گردد و ادمین می‌تواند در پی‌وی آن را ویرایش/تأیید کند.
"""

import re
from typing import Dict, List, Optional, Tuple

from ..utils import normalize_digits
from .fields import _iter_lines, clean_label, is_quote_stop, parse_label_line

# نگاشت فیلد → کلیدهای برچسب (به ترتیب اولویت؛ «دقیق» مقدم است)
FIELD_KEYS: Dict[str, Tuple[str, ...]] = {
    "anime_name": (
        "انیمه", "anime", "نام انیمه", "نام رومی", "نام انگلیسی", "نام",
        "عنوان", "name", "title",
    ),
    "season": ("فصل", "season"),
    "part": ("پارت", "part"),
    "episodes": (
        "تعداد قسمت", "تعداد قسمتها", "تعداد قسمت ها", "قسمت",
        "episodes", "episode",
    ),
    "summary": (
        "خلاصه داستان", "خلاصهی داستان", "خلاصه", "داستان",
        "synopsis", "summary",
    ),
    "score": ("امتیاز", "رتبه", "score", "rating"),
    "genres": ("ژانر", "ژانرها", "genre", "genres"),
    "age_rating": ("رده سنی", "ردهی سنی", "رده", "سن", "age rating", "age"),
    "release_year": ("سال انتشار", "سال", "year"),
    "release_season": ("فصل انتشار", "فصل پخش", "release season"),
    "studio": ("استودیو", "سازنده", "studio"),
}

EMPTY_METADATA: Dict[str, str] = {
    "anime_name": "",
    "season": "",
    "part": "",
    "episodes": "",
    "summary": "",
    "score": "",
    "genres": "",
    "age_rating": "",
    "release_year": "",
    "release_season": "",
    "studio": "",
}

# نام فصلها (انگلیسی/فارسی) → معادل فارسی
_SEASON_WORDS = {
    "spring": "بهار", "بهار": "بهار",
    "summer": "تابستان", "تابستان": "تابستان",
    "autumn": "پاییز", "fall": "پاییز", "پاییز": "پاییز",
    "winter": "زمستان", "زمستان": "زمستان",
}

# «( کلیک کنید )» و امثال آن خلاصهٔ واقعی نیستند (خلاصه لینک است)
_SUMMARY_PLACEHOLDERS = (
    "کلیک کنید", "کلیک کن", "کلیک", "اینجا", "اینحا", "مشاهده", "لینک",
    "click", "click here", "here",
)


def _extract_season(value: str) -> str:
    """نام فصل را از داخل مقدار بیرون می‌کشد (۲۰۲۶ Spring ⇒ بهار)."""
    normalized = normalize_digits(value or "").lower()
    for word in sorted(_SEASON_WORDS, key=len, reverse=True):
        if word in normalized:
            return _SEASON_WORDS[word]
    return ""


def _clean_genres(value: str) -> str:
    """«#درام #نظامی» و «اکشن، روان‌شناختی» ⇒ «درام، نظامی» / «اکشن، روان‌شناختی»."""
    text = (value or "").strip()
    if not text:
        return ""
    # هر # بعد از فاصله (یا ابتدای متن) مرز دو ژانر است
    text = re.sub(r"(^|\s)#", r"\1,", text)
    text = text.replace("#", ",")
    parts: List[str] = []
    for chunk in re.split(r"[,،、;؛]+", text):
        chunk = _QUOTES_RE.sub("", chunk.strip()).strip()
        chunk = _EMOJI_EDGE_RE.sub("", chunk).strip()
        if chunk and chunk not in parts:
            parts.append(chunk)
    return "، ".join(parts)


def _is_placeholder_summary(value: str) -> bool:
    text = re.sub(r"[\(\[][^\)\]]*[\)\]]", "", value or "")
    text = text.strip().strip(":：").strip()
    if not text:
        return True
    return text.lower() in _SUMMARY_PLACEHOLDERS


_PERSIAN_ORDINALS = {
    "اول": "1", "یکم": "1", "دوم": "2", "سوم": "3", "چهارم": "4",
    "پنجم": "5", "ششم": "6", "هفتم": "7", "هشتم": "8", "نهم": "9",
    "دهم": "10", "یازدهم": "11", "دوازدهم": "12",
}

_NUMBER_RE = re.compile(r"\d+(?:[.,٫/–-]\d+)*")
_YEAR_RE = re.compile(r"(19|20)\d{2}")
_QUOTES_RE = re.compile(r"^[«»\"'“”‘’\s]+|[«»\"'\"'“”‘’\s]+$")
_EMOJI_EDGE_RE = re.compile(r"^[^\w\u0600-\u06FF]+|[^\w\u0600-\u06FF]+$", re.UNICODE)


def _norm_key(value: str) -> str:
    return clean_label(value)


def _match_field(label: str) -> Optional[str]:
    """کدام فیلد با این برچسب می‌خواند؟ (اولویت: تطبیق دقیق، سپس شروع‌شدن، سپس包含)"""
    best_field: Optional[str] = None
    best_score = 0
    best_len = 0

    for field, keys in FIELD_KEYS.items():
        for key in keys:
            normalized = key.lower()
            if not normalized:
                continue
            score = 0
            if label == normalized:
                score = 3
            elif label.startswith(normalized + " "):
                score = 2
            elif normalized in label:
                score = 1
            if not score:
                continue
            if score > best_score or (score == best_score and len(normalized) > best_len):
                best_score = score
                best_len = len(normalized)
                best_field = field

    return best_field


def _clean_value(value: str, keep_symbols: bool = False) -> str:
    text = (value or "").strip()
    text = _QUOTES_RE.sub("", text)
    if not keep_symbols:
        text = _EMOJI_EDGE_RE.sub("", text)
    return text.strip()


def _extract_number(value: str) -> str:
    """اولین عدد/بازهٔ عددی مقدار را برمی‌گرداند (ارقام فارسی → انگلیسی)."""
    normalized = normalize_digits(value or "")
    match = _NUMBER_RE.search(normalized)
    if match:
        return match.group(0).replace("٫", ".").replace("،", ",")

    for word, number in _PERSIAN_ORDINALS.items():
        if word in normalized:
            return number
    return ""


def _extract_year(value: str) -> str:
    normalized = normalize_digits(value or "")
    match = _YEAR_RE.search(normalized)
    return match.group(0) if match else ""


def _is_empty_marker(value: str) -> bool:
    text = (value or "").strip().lower()
    return text in (
        "-", "—", "ندارد", "نداره", "ندارد.", "بدون", "خالی", "none", "null",
    )


def extract_metadata(text: str) -> Dict[str, str]:
    """همهٔ فیلدهای متادیتا را از متن پست استخراج می‌کند."""
    result = dict(EMPTY_METADATA)
    if not text:
        return result

    lines = list(_iter_lines(text))
    fields: Dict[str, Tuple[str, int, int]] = {}
    found_label = False

    index = 0
    while index < len(lines):
        line_text, line_start, line_end = lines[index]
        parsed = parse_label_line(line_text)
        if parsed is None:
            index += 1
            continue

        label, value, _, _ = parsed
        field = _match_field(label)
        if field is None:
            index += 1
            continue

        found_label = True

        if field == "summary":
            # بلوک خلاصه: از همین سطر تا قبل از سطر برچسب‌دار بعدی
            parts = [value] if value else []
            next_index = index + 1
            while next_index < len(lines):
                next_text, _, _ = lines[next_index]
                if parse_label_line(next_text) is not None:
                    break
                if is_quote_stop(next_text):
                    break
                parts.append(next_text)
                next_index += 1
            summary_text = "\n".join(parts).strip()
            if _is_placeholder_summary(summary_text):
                summary_text = ""
            fields["summary"] = (summary_text, line_start, line_end)
            index = next_index
            continue

        if field not in fields:
            fields[field] = (value, line_start, line_end)
        index += 1

    # عنوان: اگر برچسب «نام» نبود، اولین سطر غیربرچسب‌دار عنوان است
    # (فقط وقتی متن واقعاً برچسب‌های پست دارد؛ وگرنه هر متنی «انیمه» می‌شود)
    if "anime_name" not in fields and found_label:
        fallback_title = ""
        for line_text, _, _ in lines:
            if not line_text.strip():
                continue
            if parse_label_line(line_text) is not None:
                continue
            fields["anime_name"] = (line_text, 0, len(line_text))
            break
        else:
            for line_text, _, _ in lines:
                if line_text.strip():
                    fallback_title = line_text
                    break
            if fallback_title:
                fields["anime_name"] = (fallback_title, 0, len(fallback_title))

    for field, (value, _, _) in fields.items():
        if field not in result:
            continue

        if field == "anime_name":
            result[field] = _clean_value(value)
        elif field == "summary":
            cleaned = value.strip()
            result[field] = cleaned
        elif field in ("season", "part", "episodes"):
            if _is_empty_marker(value):
                result[field] = ""
                continue
            number = _extract_number(value)
            if number:
                result[field] = number
            elif field == "season":
                # «- سینمایی» / «OVA» / «Special» بدون عدد: متن به‌عنوان فصل
                text = _clean_value(value).lstrip("-–—").strip()
                result[field] = "" if text in ("", "-", "—") else text
            else:
                result[field] = ""
        elif field == "release_year":
            result[field] = _extract_year(value)
        elif field == "genres":
            result[field] = _clean_genres(value)
        elif field == "score":
            normalized = normalize_digits(_clean_value(value))
            result[field] = normalized.replace("٫", ".")
        elif field == "age_rating":
            # «+16» و «16+» و «PG-13» باید با نمادهايشان بمانند
            result[field] = _clean_value(value, keep_symbols=True)
        elif field == "release_season":
            result[field] = _clean_value(value)
        else:
            result[field] = _clean_value(value)

    # پارت داخل خط فصل: «🏵 فصل: 1 - پارت 2»
    if not result.get("part"):
        raw_season = fields.get("season", ("", 0, 0))[0]
        if "پارت" in raw_season or "part" in raw_season.lower():
            tail = re.split(r"پارت|part", raw_season, maxsplit=1, flags=re.I)[-1]
            result["part"] = _extract_number(tail)

    # اگر «سال انتشار» فصل را هم همراه دارد (۲۰۲۶ Spring) و فیلد جداگانه پر نشده،
    # فصل را در فیلد «فصل انتشار» بگذار.
    if not result.get("release_season"):
        raw_year = fields.get("release_year", ("", 0, 0))[0]
        season = _extract_season(raw_year)
        if season:
            result["release_season"] = season

    return result


def has_any_metadata(meta: Dict[str, str]) -> bool:
    """آیا حداقل یک فیلد معنادار استخراج شده؟"""
    meaningful = (
        "anime_name", "season", "part", "episodes", "summary",
        "score", "genres", "age_rating", "release_year", "release_season",
        "studio",
    )
    return any((meta.get(key) or "").strip() for key in meaningful)


def metadata_filled_count(meta: Dict[str, str]) -> int:
    return sum(
        1
        for key in EMPTY_METADATA
        if (meta.get(key) or "").strip()
    )


def looks_like_post(text: Optional[str]) -> bool:
    """آیا این پیام شبیه پست انیمه است؟ (تشخیص پست‌های چنل تست)

    معیار: وجود حداقل یک برچسب شناخته‌شده از فیلدهای پست.
    پیام‌های عمومی دیگر (متن‌های آزاد، اطلاعیه‌ها و ...) پست محسوب نمی‌شوند.
    """
    if not text or not text.strip():
        return False

    hits = 0
    for line_text, _, _ in _iter_lines(text):
        parsed = parse_label_line(line_text)
        if parsed is None:
            continue
        label = parsed[0]
        if match_any_field(label):
            hits += 1
            if hits >= 1:
                return True
    return False


def match_any_field(label: str) -> bool:
    from .fields import match_rule

    return match_rule(label) is not None or _match_field(label) is not None