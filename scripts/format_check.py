#!/usr/bin/env python3
"""ابزار عیب\u200cیابی قالب\u200cبندی خودکار پست (بدون نیاز به تلگرام).

روش استفاده:
    python3 scripts/format_check.py path/to/post.txt
    cat post.txt | python3 scripts/format_check.py -

خروجی: پیش\u200cنمایش متنی (با ** برای بولد و > برای نقل\u200cقول) به\u200cعلاوهٔ فهرست
entityهای نهایی و تشخیص هر سطر.
"""

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bot.services.fields import (  # noqa: E402
    _iter_lines,
    build_formatted_text,
    match_rule,
    parse_label_line,
    preview_formatted_text,
)


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    source = sys.argv[1]
    if source == "-":
        text = sys.stdin.read()
    else:
        with open(source, encoding="utf-8") as handle:
            text = handle.read()
    text = text.rstrip("\n")

    clean_text, entities = build_formatted_text(text, [])
    if clean_text != text:
        print("=" * 70)
        print("متن پس از تمیزکاری مارکداون خام:")
        print("=" * 70)
        print(clean_text)

    print("=" * 70)
    print("پیش\u200cنمایش نتیجه:")
    print("=" * 70)
    print(preview_formatted_text(clean_text))

    print("=" * 70)
    print("entityهای نهایی:")
    print("=" * 70)
    for entity in entities:
        chunk = clean_text[entity["offset"]:entity["offset"] + entity["length"]]
        print(f"{entity['type']:<10} {entity['offset']:>4} +{entity['length']:<4} {chunk!r}")

    print("=" * 70)
    print("تشخیص سطرها:")
    print("=" * 70)
    for line, start, _end in _iter_lines(text):
        parsed = parse_label_line(line)
        if parsed is None:
            print(f"  ·        {line[:60]!r}")
            continue
        label, value, _vs, _ve = parsed
        rule = match_rule(label)
        action = rule["action"] if rule else "—"
        print(f"  {action:<12} {label!r} → {value[:40]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())