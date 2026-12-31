"""تمیزکاری مارکداون خامِ ورودی (اگر پست بدون parse_mode ارسال شده باشد).

اگر پست\u200cساز متن را با نشانه\u200cهای مارکداون بفرستد ولی تلگرام آن را به entity
تبدیل نکند، متن خام در چنل تست \u00ab**سال انتشار: 2026 Spring**\u00bb دیده می\u200cشود و
قالب\u200cبندی خودکار هم روی همان ستاره\u200cها حساب می\u200cکند. این ماژول نشانه\u200cها را به
entity تبدیل و از متن حذف می\u200cکند تا قالب\u200cبندی درست کار کند.

پشتیبانی\u200cشده: **bold**، __bold__، ~~strike~~، `code`، [متن](https://...) و
سطرهای نقل\u200cقول با \"> \".
"""

import re
from typing import Any, Dict, List, Tuple

# نشانه‌ها هرگز از یک سطر بیرون نمی‌روند تا یک ستارهٔ تنها نصف پست را نخورد
_INLINE_RE = re.compile(
    r"\*\*(?P<bold>[^\n]+?)\*\*"
    r"|__(?P<ubold>[^\n]+?)__"
    r"|~~(?P<strike>[^\n]+?)~~"
    r"|`(?P<code>[^`\n]+)`"
    r"|\[(?P<link_text>[^\]\n]+)\]\((?P<link_url>https?://[^\s)]+)\)",
)


def _has_markers(text: str) -> bool:
    return any(marker in text for marker in ("**", "__", "~~", "`", "]("))


def _clean_inline(
    line: str,
    base_offset: int,
    entities: List[Dict[str, Any]],
) -> str:
    out: List[str] = []
    cursor = 0
    produced = 0
    for match in _INLINE_RE.finditer(line):
        start, end = match.span()
        plain = line[cursor:start]
        out.append(plain)
        produced += len(plain)

        if match.group("bold") is not None or match.group("ubold") is not None:
            content = match.group("bold") or match.group("ubold")
            etype = "bold"
        elif match.group("strike") is not None:
            content = match.group("strike")
            etype = "strikethrough"
        elif match.group("code") is not None:
            content = match.group("code")
            etype = "code"
        else:
            content = match.group("link_text")
            etype = "text_link"

        out.append(content)
        entity: Dict[str, Any] = {
            "type": etype,
            "offset": base_offset + produced,
            "length": len(content),
        }
        if etype == "text_link":
            entity["url"] = match.group("link_url")
        entities.append(entity)
        produced += len(content)
        cursor = end

    tail = line[cursor:]
    out.append(tail)
    return "".join(out)


def strip_markdown(text: str) -> Tuple[str, List[Dict[str, Any]]]:
    """متن و entityهای استخراج\u200cشده از مارکداون خام را برمی\u200cگرداند."""
    if not text:
        return "", []

    if not _has_markers(text) and not any(
        line.startswith(">") for line in text.split("\n")
    ):
        return text, []

    entities: List[Dict[str, Any]] = []
    out_lines: List[str] = []
    offset = 0
    quote_start = None

    for line in text.split("\n"):
        quoted = False
        if line.startswith(">"):
            quoted = True
            line = line[1:]
            if line.startswith(" "):
                line = line[1:]

        cleaned = _clean_inline(line, offset, entities)
        out_lines.append(cleaned)

        if quoted:
            if quote_start is None:
                quote_start = offset
        elif quote_start is not None:
            entities.append(
                {
                    "type": "blockquote",
                    "offset": quote_start,
                    "length": offset - 1 - quote_start,
                }
            )
            quote_start = None

        offset += len(cleaned) + 1

    if quote_start is not None:
        entities.append(
            {
                "type": "blockquote",
                "offset": quote_start,
                "length": offset - 1 - quote_start,
            }
        )

    return "\n".join(out_lines), entities