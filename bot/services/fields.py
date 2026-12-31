"""برچسب‌های فیلدهای پست + قوانین ویرایش خودکار (بولد / نقل‌قول).

این ماژول قلب «ویرایش خودکار پست» است. متن پست در چنل تست به شکل
«برچسب: مقدار» سطر-به-سطر نوشته می‌شود؛ مثلاً:

    🎬 Psycho-Pass
    📺 فصل: 2
    🎞 پارت: 1
    🔢 تعداد قسمت: 22
    ⏱ زمان: 24 دقیقه
    ⭐ امتیاز: 8.6
    🏷 ژانر: اکشن، روان‌شناختی
    🔞 رده سنی: +16
    📅 سال انتشار: 2012
    📝 خلاصه داستان:
    در آینده‌ای نزدیک ...
    ⚠️ هشدار: صحنه‌های خشن

قواعد ویرایش (درخواست صریح مالک):
  • اعدادِ فیلدهای «فصل / پارت / تعداد قسمت / زمان» بولد می‌شوند.
  • کل مقدارِ فیلدهای «رده سنی / امتیاز / سال انتشار» بولد می‌شود.
  • خط خلاصه داستان و هشدارها به صورت نقل‌قول (blockquote) درمی‌آیند.

نکتهٔ فنی مهم: متن خام هرگز تغییر نمی‌کند؛ فقط entity اضافه می‌شود.
به همین دلیل entityهای قبلی پست (لینک، ایتالیک، بولد و ...) دست‌نخورده
می‌مانند و عملیات کاملاً idempotent است.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from ..utils import merge_entities, normalize_digits
from .md_clean import strip_markdown

# ---------------------------------------------------------------------------
#  قوانین فرمت‌دهی
# ---------------------------------------------------------------------------
# هر قانون: کلیدها (برچسب‌های معادل) + نوع اکشن
#   quote        → کل سطر و ادامهٔ آن تا برچسب بعدی نقل‌قول می‌شود
#   bold_value   → کل مقدار بعد از دونقطه بولد می‌شود
#   bold_numbers → فقط اعداد داخل مقدار بولد می‌شوند
#   none         → فقط برای استخراج متادیتا (بدون تغییر ظاهری)

FORMAT_RULES: List[Dict[str, Any]] = [
    {
        "keys": (
            "خلاصه داستان", "خلاصهی داستان", "خلاصه", "داستان",
            "synopsis", "summary",
        ),
        "action": "quote",
    },
    {
        # هشدار معمولاً یک خط/یک پاراگراف کوتاه است: تا اولین خط خالی نقل‌قول می‌شود
        "keys": ("هشدار", "هشدارها", "اخطار", "توجه", "warning"),
        "action": "quote",
        "stop_at_blank": True,
    },
    {
        "keys": ("رده سنی", "ردهی سنی", "رده", "سن", "age rating", "age"),
        "action": "bold_value",
    },
    {
        "keys": ("امتیاز", "رتبه", "score", "rating"),
        "action": "bold_value",
    },
    {
        "keys": ("سال انتشار", "سال", "year"),
        "action": "bold_value",
    },
    {
        # فصل انتشار (بهار/تابستان/پاییز/زمستان) همیشه کنار سال انتشار می‌آید؛
        # مقدار آن هم مثل سال بولد می‌شود.
        "keys": ("فصل انتشار", "فصل پخش", "release season", "فصل اکران"),
        "action": "bold_value",
    },
    {
        # شمارهٔ فصل انیمه (فصل ۱، فصل ۲) — فقط عدد بولد می‌شود.
        "keys": ("فصل", "season"),
        "action": "bold_numbers",
    },
    {
        "keys": ("پارت", "part"),
        "action": "bold_numbers",
    },
    {
        "keys": (
            "تعداد قسمت", "تعداد قسمتها", "تعداد قسمت ها",
            "قسمت", "episodes", "episode",
        ),
        "action": "bold_numbers",
    },
    {
        "keys": ("مدت زمان", "زمان", "مدت", "duration", "runtime"),
        "action": "bold_numbers",
    },
]

# کلیدهای تک‌کلمه‌ای که «بدون دونقطه» هم پذیرفته می‌شوند (مثلاً «فصل 2»)
# برچسب‌هایی که مقدارشان هرگز بولد نمی‌شود — حتی اگر روزی قاعده‌ای به آنها بخورد.
# (درخواست صریح مالک: نام انیمه و استودیو بولد نشوند)
NO_BOLD_KEYS = (
    "نام انیمه", "نام", "انیمه", "عنوان", "name", "title",
    "استودیو", "سازنده", "studio",
    "ژانر", "ژانرها", "genre", "genres",
)


def is_plain_label(label: str) -> bool:
    """آیا این برچسب از آن‌هایی است که مقدار آن نباید بولد شود؟"""
    for key in NO_BOLD_KEYS:
        if key and key in label:
            return True
    return False


BARE_KEYS = {
    "فصل", "پارت", "امتیاز", "ژانر", "استودیو", "زمان", "خلاصه", "هشدار",
    "قسمت", "سال", "رده",
}

# برچسبهای «نقلقول» که بدون دونقطه هم می‌آیند؛ مثل «🧧 خلاصه داستان ( کلیک کنید )»
_BARE_QUOTE_LABELS = (
    "خلاصه داستان", "خلاصهی داستان", "خلاصه", "داستان",
    "هشدارها", "هشدار", "اخطار", "توجه", "warning", "synopsis", "summary",
)

# سطر هشدار بدون برچسب: «❗| این انیمه حاوی ...» یا «⚠️ ...»
_WARN_PREFIX_RE = re.compile(r"^[❗❕⚠‼]\uFE0F?\s*[|¦]?\s*")
_WARN_LABEL = "هشدار"

_LEADING_JUNK_RE = re.compile(r"^[^\w\u0600-\u06FF]+")
_TRAILING_PAREN_RE = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]\s*$")


_LABEL_RE = re.compile(r"^(?P<label>[^:：]{1,48}?)\s*[:：]\s*(?P<value>.*)$")
_BARE_RE = re.compile(r"^(?P<label>[^\s:：]{2,24})\s+(?P<value>\S.*)$")
_NUMBER_RE = re.compile(r"\d+(?:[.,٫/]\d+)*")

# نرمال‌سازی برچسب: حذف ایموجی/نمادهای ابتدا و انتها، یکسان‌سازی فاصله‌ها
_EDGE_JUNK_RE = re.compile(r"^[^\w\u0600-\u06FF]+|[^\w\u0600-\u06FF]+$", re.UNICODE)
# خطهایی که بلوک نقل‌قول را قطع می‌کنند: امضای کانال، هشتگها، باکس دانلود، خط جداکننده
_QUOTE_STOP_PREFIXES = ("🌸", "🏷", "📥", "🚩", "📦", "🎞️", "🎞", "🎬")
_SEPARATOR_CHARS = set("-–—―━─﹘﹣－_ـ")


def is_quote_stop(line: str) -> bool:
    """آیا این خط پایان بلوک نقل‌قول است؟ (امضا/هشتگ/باکس دانلود/جداکننده)"""
    text = (line or "").strip()
    if not text:
        return False
    if text.startswith(_QUOTE_STOP_PREFIXES):
        return True
    if len(text) >= 4 and all(ch in _SEPARATOR_CHARS for ch in text):
        return True
    return False


_MULTI_SPACE_RE = re.compile(r"\s+")


def clean_label(raw: str) -> str:
    """برچسب خام را به شکل مقایسه‌پذیر درمی‌آورد (بدون ایموجی و فاصله‌های اضافه)."""
    text = normalize_digits(raw or "")
    text = _EDGE_JUNK_RE.sub("", text)
    text = _MULTI_SPACE_RE.sub(" ", text)
    return text.strip().lower()


def bare_quote_label(line: str) -> Optional[str]:
    """برچسب نقل‌قولِ بدون دونقطه را تشخیص می‌دهد.

    مثال: «🧧 خلاصه داستان ( کلیک کنید )» ⇒ «خلاصه داستان»
    بخش پرانتزی انتهایی نادیده گرفته می‌شود چون فقط راهنمای کلیک است.
    """
    text = (line or "").strip()
    text = _LEADING_JUNK_RE.sub("", text)
    text = _TRAILING_PAREN_RE.sub("", text)
    text = text.strip().strip(":：").strip()
    label = clean_label(text)
    if not label:
        return None
    for key in _BARE_QUOTE_LABELS:
        if label == clean_label(key):
            return clean_label(key)
    return None



def parse_label_line(line: str) -> Optional[Tuple[str, str, int, int]]:
    """سطر را به (برچسب نرمال‌شده، مقدار، آ offset شروع مقدار، offset پایان) می‌شکند.

    خروجی None یعنی این سطر یک سطر برچسب‌دار نیست.
    """
    if not line or ":" not in line and "：" not in line:
        # سطر هشدار بدون برچسب («❗| ...») ⇒ مثل برچسب «هشدار» رفتار کن
        warn = _WARN_PREFIX_RE.match(line or "")
        if warn:
            rest = line[warn.end():]
            value = rest.strip()
            if value:
                start = warn.end() + (len(rest) - len(rest.lstrip()))
                return _WARN_LABEL, value, start, start + len(value)

        # برچسب نقل‌قول بدون دونقطه («🧧 خلاصه داستان ( کلیک کنید )»)
        bare_label = bare_quote_label(line)
        if bare_label is not None:
            return bare_label, "", 0, 0

        # حالت بدون دونقطه: فقط کلیدهای تک‌کلمه‌ای شناخته‌شده
        match = _BARE_RE.match(line)
        if not match:
            return None
        label = clean_label(match.group("label"))
        if label not in BARE_KEYS:
            return None
        value = match.group("value").strip()
        if not value:
            return None
        value_start = match.start("value")
        return label, value, value_start, value_start + len(value)

    match = _LABEL_RE.match(line)
    if not match:
        return None

    raw_label = match.group("label")
    label = clean_label(raw_label)
    if not label:
        return None

    # برچسب نباید جملهٔ کامل باشد (حداکثر ۴ کلمه)
    if len(label) > 40 or len(label.split()) > 4:
        return None
    if "http" in label or label.startswith("-") or label.startswith("•"):
        return None

    raw_value = match.group("value")
    value = raw_value.strip()
    if not value:
        # برچسب خالی هم می‌تواند شروع یک بلوک باشد (مثل «خلاصه داستان:»)
        value = ""

    value_start = match.start("value")
    # `\s*` قبل از مقدار، فاصله‌های ابتدایی را مصرف کرده است؛ برای اطمینان
    # اگر فاصله‌ای باقی مانده باشد، آفست از اولین نویسهٔ غیرفاصله شروع می‌شود.
    leading = len(raw_value) - len(raw_value.lstrip())
    value_start += leading
    value_end = value_start + len(value)
    return label, value, value_start, value_end


def match_rule(label: str) -> Optional[Dict[str, Any]]:
    """طولانی‌ترین کلید منطبق با برچسب را پیدا می‌کند."""
    best_key_len = 0
    best_rule: Optional[Dict[str, Any]] = None

    for rule in FORMAT_RULES:
        for key in rule["keys"]:
            normalized_key = key.lower()
            if not normalized_key:
                continue
            if normalized_key == label or normalized_key in label:
                if len(normalized_key) > best_key_len:
                    best_key_len = len(normalized_key)
                    best_rule = rule

    return best_rule


# ---------------------------------------------------------------------------
#  ویرایش خودکار
# ---------------------------------------------------------------------------
def _iter_lines(text: str):
    """(متن سطر، offset شروع، offset پایان بدون کاراکتر خط جدید)."""
    offset = 0
    for line in text.split("\n"):
        yield line, offset, offset + len(line)
        offset += len(line) + 1


def _number_spans(value: str) -> List[Tuple[int, int]]:
    return [
        (match.start(), match.end())
        for match in _NUMBER_RE.finditer(value)
    ]


def _subtract(ranges, cuts):
    """بازه‌های `ranges` را به تکه‌های بیرون از `cuts` می‌شکند."""
    cuts = sorted((max(0, int(s)), int(e)) for s, e in cuts if e > s)
    pieces: List[Tuple[int, int]] = []
    for start, end in ranges:
        cursor = start
        for cut_start, cut_end in cuts:
            if cut_end <= cursor:
                continue
            if cut_start >= end:
                break
            if cut_start > cursor:
                pieces.append((cursor, min(cut_start, end)))
            cursor = max(cursor, cut_end)
            if cursor >= end:
                break
        if cursor < end:
            pieces.append((cursor, end))
    return [(s, e) for s, e in pieces if e > s]


def _intersect(rng, allowed):
    """اشتراک یک بازه با مجموعهٔ بازه‌های مجاز."""
    start, end = rng
    pieces: List[Tuple[int, int]] = []
    for lo, hi in sorted(allowed):
        left, right = max(start, lo), min(end, hi)
        if right > left:
            pieces.append((left, right))
    return pieces


def is_emoji_led(line: str) -> bool:
    """آیا سطر با ایموجی/نماد شروع می‌شود؟ (یعنی سطر فیلد/بخش جدید است)

    هر سطری که با ایموجی شروع شود، شروع یک فیلد یا بخش تازه است و بلوک
    نقل‌قولِ خلاصه/هشدار نباید آن را قورت بدهد.
    """
    text = (line or "").strip()
    if not text:
        return False
    first = text[0]
    if first.isalnum() or first == "_" or "\u0600" <= first <= "\u06FF":
        return False
    return True


def format_post_entities(
    text: str,
    entities: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """فهرست نهایی entityها را برمی‌گرداند (تمیزکاری entityهای قبلی + جدید).

    متن هرگز تغییر نمی‌شود؛ فقط entityها اضافه/حذف می‌شوند. سه کار انجام می‌شود:
      ۱) بولدهای درست (طبق FORMAT_RULES) اضافه می‌شوند؛
      ۲) بلوک‌های نقل‌قول (خلاصه/هشدار) اضافه می‌شوند؛
      ۳) بولد/نقل‌قولِ نادرستِ قبلی پاک می‌شود تا نتیجه دقیقاً همان چیزی باشد
         که خواسته شده — مثلاً اگر پست از قبل بولدِ «🍀 سال انتشار:» را داشته
         باشد، فقط «2026 Spring» بولد می‌ماند و بلوک نقل‌قول روی خط استودیو
         امتداد پیدا نمی‌کند.
    """
    if not text:
        return list(entities or [])

    base = [dict(item) for item in (entities or [])]
    lines = list(_iter_lines(text))

    bold_ranges: List[Tuple[int, int]] = []
    quote_ranges: List[Tuple[int, int]] = []
    # نواحی‌ای که بولد در آن‌ها مجاز نیست (خط فیلد به‌جز مقدار، خطوط بدون بولد، ...)
    strip_zones: List[Tuple[int, int]] = []

    index = 0
    while index < len(lines):
        line_text, line_start, line_end = lines[index]
        parsed = parse_label_line(line_text)
        if parsed is None:
            index += 1
            continue

        label, value, value_start, value_end = parsed
        rule = match_rule(label)
        plain = is_plain_label(label)
        action = rule["action"] if rule else None
        if plain:
            action = None

        line_bold: List[Tuple[int, int]] = []
        if action == "bold_value":
            if value_end > value_start:
                line_bold.append((line_start + value_start, line_start + value_end))
        elif action == "bold_numbers":
            for num_start, num_end in _number_spans(value):
                line_bold.append(
                    (line_start + value_start + num_start, line_start + value_start + num_end)
                )

        bold_ranges.extend(line_bold)

        if action == "quote":
            # بلوک نقل‌قول: از همین سطر تا قبل از سطر بعدیِ «فیلد/بخش»
            # (خط خالی، سطر ایموجی‌دار، برچسب‌دار، امضای کانال یا خط جداکننده)
            last_end = line_end
            next_index = index + 1
            while next_index < len(lines):
                next_text, _, next_end = lines[next_index]
                if parse_label_line(next_text) is not None:
                    break
                if is_quote_stop(next_text):
                    break
                if is_emoji_led(next_text):
                    break
                if not next_text.strip():
                    break
                last_end = next_end
                next_index += 1
            if last_end > line_start:
                quote_ranges.append((line_start, last_end))
            # روی خودِ سطر خلاصه/هشدار بولد مجاز نیست
            strip_zones.extend(_subtract([(line_start, line_end)], line_bold))
            index = next_index
            continue

        # هر سطر فیلد: فقط بولدهای محاسبه‌شده مجازند؛ بقیهٔ بولدها پاک می‌شوند
        strip_zones.extend(_subtract([(line_start, line_end)], line_bold))
        index += 1

    cleaned: List[Dict[str, Any]] = []
    for entity in base:
        try:
            etype = str(entity.get("type") or "")
            offset = int(entity.get("offset", 0))
            length = int(entity.get("length", 0))
        except (TypeError, ValueError):
            continue
        if not etype or length <= 0 or offset < 0:
            continue

        rng = [(offset, offset + length)]
        if etype == "bold":
            # بولد قبلی فقط بیرون از نواحی ممنوعه و بیرون از بولدهای محاسبه‌شده می‌ماند
            pieces = _subtract(_subtract(rng, strip_zones), bold_ranges)
        elif etype == "blockquote":
            # نقل‌قول قبلی فقط داخل بلوک‌های محاسبه‌شده می‌ماند (بقیه‌اش حذف می‌شود)
            pieces = []
            for start, end in _subtract(rng, quote_ranges):
                pieces.extend(_intersect((start, end), quote_ranges))
        else:
            pieces = rng

        for start, end in pieces:
            if end <= start:
                continue
            item = dict(entity)
            item["offset"] = start
            item["length"] = end - start
            cleaned.append(item)

    added: List[Dict[str, Any]] = [
        {"type": "bold", "offset": start, "length": end - start}
        for start, end in bold_ranges
        if end > start
    ]
    added.extend(
        {"type": "blockquote", "offset": start, "length": end - start}
        for start, end in quote_ranges
        if end > start
    )

    return merge_entities(cleaned, added)


def build_formatted_text(
    text: str,
    entities: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[str, List[Dict[str, Any]]]:
    """متن نهایی + entityهای نهایی پست را می‌سازد.

    اول مارکداون خام (اگر پست بدون parse_mode آمده باشد) به entity تبدیل و از متن
    حذف می‌شود، بعد قالب‌بندی خودکار (بولد/نقل‌قول) اعمال می‌شود.
    """
    clean_text, md_entities = strip_markdown(text)
    base = merge_entities([dict(e) for e in (entities or [])], md_entities)
    return clean_text, format_post_entities(clean_text, base)


def needs_formatting(
    text: str,
    entities: Optional[List[Dict[str, Any]]] = None,
) -> bool:
    """آیا چیزی برای اعمال وجود دارد؟ (متن یا entity باید عوض شود)"""
    final_text, final = build_formatted_text(text, entities)
    if final_text != text:
        return True
    current = merge_entities([dict(e) for e in (entities or [])], [])
    current_keys = {
        (item.get("type"), item.get("offset"), item.get("length"))
        for item in current
    }
    final_keys = {
        (item.get("type"), item.get("offset"), item.get("length"))
        for item in final
    }
    return bool(final_keys ^ current_keys)


def preview_formatted_text(text: str) -> str:
    """پیش‌نمایش متنی از نتیجهٔ ویرایش (برای تست و دیباگ — با ** و >)."""
    entities = format_post_entities(text, [])
    if not entities:
        return text

    marks: Dict[int, List[str]] = {}
    for entity in entities:
        etype = entity.get("type")
        if etype == "blockquote":
            continue
        start = entity["offset"]
        end = start + entity["length"]
        marks.setdefault(start, []).append("**")
        marks.setdefault(end, []).append("**")

    parts: List[str] = []
    cursor = 0
    for entity in entities:
        if entity.get("type") != "blockquote":
            continue
        start = entity["offset"]
        end = start + entity["length"]
        if start < cursor:
            continue
        parts.append(text[cursor:start])
        quoted = text[start:end].replace("\n", "\n> ")
        parts.append("> " + quoted)
        cursor = end
    parts.append(text[cursor:])
    quoted_text = "".join(parts)

    # بولدها روی متن نقل‌قول‌شده اعمال می‌شوند
    output: List[str] = []
    for index, char in enumerate(quoted_text):
        for marker in marks.get(index, []):
            output.append(marker)
        output.append(char)
    for marker in marks.get(len(quoted_text), []):
        output.append(marker)
    return "".join(output)