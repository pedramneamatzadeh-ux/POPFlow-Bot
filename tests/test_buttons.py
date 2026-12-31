"""تست مدل دکمه‌های شیشه‌ای."""

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from telegram import InlineKeyboardButton  # noqa: E402

from bot.constants import MAX_BUTTONS  # noqa: E402
from bot.services.buttons import (  # noqa: E402
    build_buttons_markup,
    deserialize_buttons,
    group_buttons_by_row,
    move_button,
    normalize_button_item,
    normalize_buttons,
    serialize_buttons,
)


class ButtonModelTests(unittest.TestCase):
    def test_normalize_url_button(self):
        item = normalize_button_item(
            {"text": "مشاهده", "url": "https://t.me/x", "style": "primary"}
        )
        self.assertEqual(item["type"], "url")
        self.assertEqual(item["style"], "primary")
        self.assertEqual(item["row"], 0)

    def test_invalid_items_are_dropped(self):
        self.assertIsNone(normalize_button_item({"text": "", "url": "https://t.me/x"}))
        self.assertIsNone(normalize_button_item({"text": "x", "url": ""}))

    def test_style_normalization(self):
        item = normalize_button_item({"text": "x", "url": "https://t.me/x", "style": "nope"})
        self.assertIsNone(item["style"])

    def test_row_splitting_max_four(self):
        buttons = [
            {"text": f"b{i}", "url": "https://t.me/x", "row": 0}
            for i in range(6)
        ]
        normalized = normalize_buttons(buttons)
        rows = group_buttons_by_row(normalized)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(rows[0]), 4)
        self.assertEqual(len(rows[1]), 2)

    def test_max_buttons_cap(self):
        buttons = [
            {"text": f"b{i}", "url": "https://t.me/x", "row": i // 4}
            for i in range(MAX_BUTTONS + 5)
        ]
        normalized = normalize_buttons(buttons)
        self.assertEqual(len(normalized), MAX_BUTTONS)

    def test_serialize_roundtrip(self):
        buttons = [
            {"text": "لینک", "url": "https://t.me/x", "style": "success"},
            {"text": "پاپ", "popup_text": "سلام", "type": "popup"},
            {"text": "کپی", "copy_text": "متن", "type": "copy"},
        ]
        raw = serialize_buttons(buttons)
        restored = deserialize_buttons(raw)
        self.assertEqual(len(restored), 3)
        self.assertEqual(restored[0]["url"], "https://t.me/x")
        self.assertEqual(restored[1]["popup_text"], "سلام")
        self.assertEqual(restored[2]["copy_text"], "متن")

    def test_build_markup(self):
        buttons = [
            {"text": "لینک", "url": "https://t.me/x", "style": "success"},
            {"text": "پاپ", "popup_text": "سلام", "type": "popup"},
        ]
        markup = build_buttons_markup(buttons, post_id=7)
        self.assertIsNotNone(markup)
        first = markup.inline_keyboard[0][0]
        self.assertIsInstance(first, InlineKeyboardButton)
        self.assertEqual(first.url, "https://t.me/x")
        self.assertEqual(first.style, "success")
        second = markup.inline_keyboard[0][1]
        self.assertEqual(second.callback_data, "pop:7:1")

    def test_build_markup_none_when_empty(self):
        self.assertIsNone(build_buttons_markup([]))

    def test_move_button_right(self):
        buttons = [
            {"text": "a", "url": "https://t.me/x", "row": 0},
            {"text": "b", "url": "https://t.me/x", "row": 0},
        ]
        moved, new_index = move_button(buttons, 0, "right")
        self.assertEqual([b["text"] for b in moved], ["b", "a"])
        self.assertEqual(new_index, 1)
        self.assertEqual(moved[new_index]["text"], "a")

    def test_move_button_new_row(self):
        buttons = [{"text": "a", "url": "https://t.me/x", "row": 0}]
        moved, new_index = move_button(buttons, 0, "new_row")
        self.assertEqual(moved[0]["row"], 0)
        self.assertEqual(new_index, 0)

    def test_move_button_up_reports_the_moved_button(self):
        """باگ قدیمی: بعد از جابه‌جایی، ایندکس دکمهٔ اشتباه برای رنگ/ویرایش برمی‌گشت."""
        buttons = [
            {"text": "بالا", "url": "https://t.me/x", "row": 0},
            {"text": "پایین", "url": "https://t.me/x", "row": 1},
        ]
        moved, new_index = move_button(buttons, 1, "up")
        self.assertEqual(moved[new_index]["text"], "پایین")
        self.assertEqual(new_index, 0)
        self.assertEqual([b["text"] for b in moved], ["پایین", "بالا"])

    def test_move_button_down_reports_the_moved_button(self):
        buttons = [
            {"text": "بالا", "url": "https://t.me/x", "row": 0},
            {"text": "پایین", "url": "https://t.me/x", "row": 1},
        ]
        moved, new_index = move_button(buttons, 0, "down")
        self.assertEqual(moved[new_index]["text"], "بالا")
        self.assertEqual(new_index, 1)

if __name__ == "__main__":
    unittest.main()