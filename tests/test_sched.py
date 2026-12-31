"""پیشنویس زمانبندی: تاریخ میلادی + ساعت تهران (پنل POPIC)."""

import os
import sys
import tempfile
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bot.config import config  # noqa: E402
from bot.database import db  # noqa: E402
from bot.services.sched import (  # noqa: E402
    days_in_month,
    default_draft,
    draft_from_utc,
    draft_local,
    get_draft,
    set_draft,
)
from bot.utils import TEHRAN_TZ, now_tehran  # noqa: E402


class _Ctx:
    def __init__(self):
        self.user_data = {}


class SchedTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_path = db.path
        self._orig_owner = config.OWNER_ID
        config.OWNER_ID = 5240053330
        db.path = os.path.join(self._tmp.name, "popflow.db")
        db.init()

    def tearDown(self) -> None:
        db.path = self._orig_path
        config.OWNER_ID = self._orig_owner
        self._tmp.cleanup()

    def test_default_draft_is_now_in_tehran(self):
        draft = default_draft()
        now = now_tehran()
        self.assertEqual(
            (draft["year"], draft["month"], draft["day"], draft["hour"]),
            (now.year, now.month, now.day, now.hour),
        )

    def test_days_in_month_handles_leap_year(self):
        self.assertEqual(days_in_month(2028, 2), 29)
        self.assertEqual(days_in_month(2026, 2), 28)
        self.assertEqual(days_in_month(2026, 4), 30)

    def test_set_draft_clamps_day_to_month_length(self):
        ctx = _Ctx()
        draft = set_draft(ctx, 1, year=2026, month=2, day=31)
        self.assertEqual(draft["day"], 28)
        draft = set_draft(ctx, 1, month=4)
        self.assertEqual(draft["day"], 28)

    def test_set_draft_clamps_hour_and_minute(self):
        ctx = _Ctx()
        draft = set_draft(ctx, 1, hour=99, minute=-5)
        self.assertEqual(draft["hour"], 23)
        self.assertEqual(draft["minute"], 0)

    def test_draft_from_utc_uses_tehran_clock(self):
        # 2027-01-05 07:30 UTC = 11:00 Tehran
        draft = draft_from_utc("2027-01-05T07:30:00+00:00")
        self.assertEqual(
            (draft["year"], draft["month"], draft["day"], draft["hour"], draft["minute"]),
            (2027, 1, 5, 11, 0),
        )

    def test_draft_local_is_tehran_aware(self):
        draft = {"year": 2027, "month": 1, "day": 5, "hour": 11, "minute": 0}
        local = draft_local(draft)
        self.assertEqual(local.tzinfo, TEHRAN_TZ)
        self.assertEqual(local.strftime("%Y-%m-%d %H:%M"), "2027-01-05 11:00")

    def test_draft_store_follows_the_open_post(self):
        ctx = _Ctx()
        draft = get_draft(ctx, 1)
        self.assertEqual(draft["post_id"], 1)
        set_draft(ctx, 1, hour=3)
        self.assertEqual(get_draft(ctx, 1)["hour"], 3)

        # باز شدن پنل یک پست دیگر، پیشنویس را از نو (از زمان ثبتشدهٔ آن پست) میسازد
        other = get_draft(ctx, 2)
        self.assertEqual(other["post_id"], 2)
        self.assertNotEqual(other, get_draft(ctx, 1))


if __name__ == "__main__":
    unittest.main()