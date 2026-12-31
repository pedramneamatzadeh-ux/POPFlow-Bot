"""تست انتساب خودکار اسلات و اعتبارسنجی زمان."""

import os
import sys
import unittest
from datetime import datetime

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bot.services.slots import (  # noqa: E402
    find_free_slot,
    parse_slot,
    validate_future_schedule,
)
from bot.utils import TEHRAN_TZ  # noqa: E402

SLOTS = ["08:00", "11:00", "14:00", "17:00", "20:00", "23:00"]


class SlotTests(unittest.TestCase):
    def test_parse_slot(self):
        self.assertEqual(parse_slot("08:00"), (8, 0))
        self.assertEqual(parse_slot("23:30"), (23, 30))
        self.assertIsNone(parse_slot("25:00"))
        self.assertIsNone(parse_slot("abc"))
        self.assertIsNone(parse_slot(""))

    def test_next_slot_after_now(self):
        now = datetime(2026, 12, 28, 9, 30, tzinfo=TEHRAN_TZ)
        slot = find_free_slot(SLOTS, now, lambda date_key: set())
        self.assertEqual(slot.hour, 11)
        self.assertEqual(slot.minute, 0)

    def test_skip_occupied_slots(self):
        now = datetime(2026, 12, 28, 7, 0, tzinfo=TEHRAN_TZ)
        slot = find_free_slot(
            SLOTS, now, lambda date_key: {"08:00", "11:00"}
        )
        self.assertEqual(slot.hour, 14)

    def test_roll_over_to_next_day(self):
        now = datetime(2026, 12, 28, 23, 30, tzinfo=TEHRAN_TZ)
        slot = find_free_slot(
            SLOTS,
            now,
            lambda date_key: {"08:00", "11:00"} if date_key == "2026-12-28" else set(),
        )
        self.assertEqual(slot.day, 29)
        self.assertEqual(slot.hour, 8)

    def test_validate_future(self):
        ok, error = validate_future_schedule(
            2026, 12, 28, 11, 0,
            now_local=datetime(2026, 12, 28, 9, 0, tzinfo=TEHRAN_TZ),
        )
        self.assertTrue(ok, error)

        ok, error = validate_future_schedule(
            2026, 12, 28, 8, 0,
            now_local=datetime(2026, 12, 28, 9, 0, tzinfo=TEHRAN_TZ),
        )
        self.assertFalse(ok)
        self.assertTrue(error)

    def test_validate_invalid_minute(self):
        ok, error = validate_future_schedule(
            2026, 12, 28, 11, 99,
            now_local=datetime(2026, 12, 28, 9, 0, tzinfo=TEHRAN_TZ),
        )
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()