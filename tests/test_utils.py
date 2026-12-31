"""تست ابزارهای مشترک: شناسهٔ پست، نرمال‌سازی اعداد، لینک پیام."""

import os
import sys
import unittest
from datetime import datetime, timezone

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bot.utils import (  # noqa: E402
    TEHRAN_TZ,
    build_message_link,
    build_post_code,
    entities_from_utf16,
    entities_to_utf16,
    fmt_tehran,
    normalize_digits,
    parse_time_input,
    parse_utc_iso,
    py_index_to_utf16,
    utf16_index_to_py,
)


class CodeTests(unittest.TestCase):
    def test_minutes_always_included(self):
        self.assertEqual(
            build_post_code(datetime(2026, 12, 28, 11, 0, tzinfo=TEHRAN_TZ)),
            "#P20261228_1100",
        )
        self.assertEqual(
            build_post_code(datetime(2026, 12, 28, 23, 0, tzinfo=TEHRAN_TZ)),
            "#P20261228_2300",
        )

    def test_quarter_hour_code(self):
        self.assertEqual(
            build_post_code(datetime(2026, 12, 28, 2, 15, tzinfo=TEHRAN_TZ)),
            "#P20261228_0215",
        )
        self.assertEqual(
            build_post_code(datetime(2026, 12, 28, 8, 5, tzinfo=TEHRAN_TZ)),
            "#P20261228_0805",
        )

    def test_same_hour_different_minute_is_unique(self):
        a = build_post_code(datetime(2026, 12, 28, 11, 0, tzinfo=TEHRAN_TZ))
        b = build_post_code(datetime(2026, 12, 28, 11, 30, tzinfo=TEHRAN_TZ))
        self.assertNotEqual(a, b)

    def test_all_codes_have_same_shape(self):
        codes = [
            build_post_code(datetime(2026, 12, 28, h, m, tzinfo=TEHRAN_TZ))
            for h in (0, 2, 11, 23)
            for m in (0, 5, 15, 59)
        ]
        self.assertEqual(len(set(codes)), len(codes))
        for code in codes:
            self.assertRegex(code, r"^#P\d{8}_\d{4}$")


class MiscTests(unittest.TestCase):
    def test_normalize_digits(self):
        self.assertEqual(normalize_digits("۱۲:۳۰"), "12:30")
        self.assertEqual(normalize_digits("۸.۶"), "8.6")

    def test_parse_time_input(self):
        self.assertEqual(parse_time_input("2:15"), (2, 15))
        self.assertEqual(parse_time_input("۲۳"), (23, 0))
        self.assertIsNone(parse_time_input("25:00"))
        self.assertIsNone(parse_time_input("abc"))

    def test_fmt_tehran_has_only_persian_digits(self):
        text = fmt_tehran("2026-12-31T20:00:00+00:00", with_gregorian=True)
        # بخش شمسی/ساعت فقط رقم فارسی دارد (بخش میلادی داخل پرانتز عمداً لاتین است)
        jalali_part = text.split("(")[0]
        self.assertNotRegex(jalali_part, r"[0-9]")
        self.assertIn("—", jalali_part)

    def test_fmt_tehran_midnight_minutes(self):
        text = fmt_tehran(datetime(2026, 12, 31, 0, 5, tzinfo=timezone.utc))
        self.assertIn("۰۳:۳۵", text)

    def test_parse_utc_iso_variants(self):
        for raw in (
            "2026-12-31 20:00:00",
            "2026-12-31T20:00:00+00:00",
            "2026-12-31T20:00:00Z",
        ):
            self.assertEqual(parse_utc_iso(raw).hour, 20)
        self.assertIsNone(parse_utc_iso("garbage"))

    def test_message_link_private_channel(self):
        self.assertEqual(
            build_message_link(-100123, None, 55), "https://t.me/c/123/55"
        )
        self.assertEqual(
            build_message_link(-100123, "popanime", 55),
            "https://t.me/popanime/55",
        )


class Utf16OffsetTests(unittest.TestCase):
    """آفست تلگرام UTF-16 است؛ ایموجی‌های خارج از BMP دو واحد حساب می‌شوند."""

    TEXT = "🏵 فصل: 5\n🤝 استودیو سازنده: Connect\n"

    def test_astral_emoji_counts_as_two_units(self):
        index = self.TEXT.index("5")
        self.assertEqual(py_index_to_utf16(self.TEXT, index), index + 1)

    def test_round_trip(self):
        for index in range(len(self.TEXT) + 1):
            units = py_index_to_utf16(self.TEXT, index)
            self.assertEqual(utf16_index_to_py(self.TEXT, units), index)

    def test_surrogate_pair_boundary(self):
        # آفست وسط یک جفت جانشین به ابتدای همان کاراکتر برمی‌گردد
        emoji = self.TEXT.index("🏵")
        self.assertEqual(utf16_index_to_py(self.TEXT, emoji + 1), emoji + 1)

    def test_entities_round_trip_keeps_the_same_substring(self):
        entities = [
            {"type": "bold", "offset": self.TEXT.index("5"), "length": 1},
            {
                "type": "blockquote",
                "offset": self.TEXT.index("🤝"),
                "length": len("🤝 استودیو سازنده: Connect"),
            },
        ]
        sent = entities_to_utf16(self.TEXT, entities)
        back = entities_from_utf16(self.TEXT, sent)
        for original, decoded in zip(entities, back):
            chunk = self.TEXT[
                decoded["offset"]:decoded["offset"] + decoded["length"]
            ]
            self.assertEqual(
                chunk,
                self.TEXT[original["offset"]:original["offset"] + original["length"]],
            )

    def test_python_offsets_would_land_on_the_wrong_text(self):
        """مستندسازی باگ قدیمی: اگر آفست پایتون به‌عنوان UTF-16 برود، جای درست نیست."""
        start = self.TEXT.index("🤝")
        length = len("🤝 استودیو سازنده: Connect")
        wrong_start = utf16_index_to_py(self.TEXT, start)
        wrong_end = utf16_index_to_py(self.TEXT, start + length)
        intended = self.TEXT[start:start + length]
        rendered = self.TEXT[wrong_start:wrong_end]
        # به اندازهٔ ایموجی‌های قبل جابه‌جا می‌افتد و آخرش می‌بُرد
        self.assertNotEqual(rendered, intended)
        self.assertLess(len(rendered), len(intended))
        self.assertFalse(rendered.endswith("Connect"))


if __name__ == "__main__":
    unittest.main()