"""تست ابزارهای مشترک: شناسهٔ پست، نرمال‌سازی اعداد، لینک پیام."""

import os
import sys
import unittest
from datetime import datetime

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bot.utils import (  # noqa: E402
    TEHRAN_TZ,
    build_message_link,
    build_post_code,
    normalize_digits,
    parse_time_input,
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

    def test_message_link_private_channel(self):
        self.assertEqual(
            build_message_link(-100123, None, 55), "https://t.me/c/123/55"
        )
        self.assertEqual(
            build_message_link(-100123, "popanime", 55),
            "https://t.me/popanime/55",
        )


if __name__ == "__main__":
    unittest.main()