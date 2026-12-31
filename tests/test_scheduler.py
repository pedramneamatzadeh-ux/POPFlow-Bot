"""تست انتشار در زمان مقرر (اسکژولر) — فقط پست‌های تأییدشده منتشر می‌شوند."""

import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))

from bot.config import config  # noqa: E402
from bot.constants import STATUS_CONFIRMED, STATUS_PUBLISHED, STATUS_TENTATIVE  # noqa: E402
from bot.database import db  # noqa: E402
from bot.services.scheduler import process_due_posts  # noqa: E402
from fakes import FakeBot  # noqa: E402


class SchedulerTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_path = db.path
        self._orig_owner = config.OWNER_ID
        self._orig_admins = list(config.ADMIN_IDS)
        self._orig_main = config.MAIN_CHANNEL
        self._orig_test = config.TEST_CHANNEL

        config.OWNER_ID = 5240053330
        config.ADMIN_IDS = []
        config.TEST_CHANNEL = None
        config.MAIN_CHANNEL = None

        db.path = os.path.join(self._tmp.name, "popflow.db")
        db.init()
        db.set_channel("test", -100123, title="Test", username="")
        db.set_channel("main", -100999, title="Main", username="popanime")
        self.bot = FakeBot()

    def tearDown(self) -> None:
        db.path = self._orig_path
        config.OWNER_ID = self._orig_owner
        config.ADMIN_IDS = self._orig_admins
        config.MAIN_CHANNEL = self._orig_main
        config.TEST_CHANNEL = self._orig_test
        self._tmp.cleanup()

    def _post(self, status: str, when: str, code: str) -> int:
        post_id = db.create_post(
            test_chat_id=-100123,
            test_msg_id=10,
            text="🎬 Anime",
            anime_name="Anime",
            created_by=5240053330,
        )
        db.set_tentative(post_id, when, "2026-12-28", "11:00", code)
        if status == STATUS_CONFIRMED:
            db.confirm_post(post_id, "2026-12-27 10:00:00")
        return post_id

    async def test_only_confirmed_posts_are_published(self):
        tentative_id = self._post(STATUS_TENTATIVE, "2026-12-28 08:00:00", "#P1")
        confirmed_id = self._post(STATUS_CONFIRMED, "2026-12-28 08:00:00", "#P2")

        now = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)
        sent = await process_due_posts(self.bot, now_utc=now)

        self.assertEqual(sent, 1)
        self.assertEqual(db.get_post(confirmed_id)["status"], STATUS_PUBLISHED)
        self.assertEqual(db.get_post(tentative_id)["status"], STATUS_TENTATIVE)

        # کپی از چنل تست + اتصال دکمه‌ها
        copy_calls = self.bot.calls_of("copy_message")
        self.assertEqual(len(copy_calls), 1)
        self.assertEqual(copy_calls[0]["chat_id"], -100999)
        self.assertEqual(copy_calls[0]["from_chat_id"], -100123)

    async def test_publish_twice_is_not_possible(self):
        post_id = self._post(STATUS_CONFIRMED, "2026-12-28 08:00:00", "#P3")
        now = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)
        first = await process_due_posts(self.bot, now_utc=now)
        second = await process_due_posts(self.bot, now_utc=now)
        self.assertEqual(first, 1)
        self.assertEqual(second, 0)
        self.assertEqual(db.get_post(post_id)["status"], STATUS_PUBLISHED)

    async def test_failed_publish_marks_failed(self):
        post_id = self._post(STATUS_CONFIRMED, "2026-12-28 08:00:00", "#P4")

        class BrokenBot(FakeBot):
            async def copy_message(self, **kwargs):
                raise RuntimeError("boom")

            async def send_message(self, **kwargs):
                if kwargs.get("chat_id") == -100999:
                    raise RuntimeError("boom")
                return await FakeBot.send_message(self, **kwargs)

        now = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)
        sent = await process_due_posts(BrokenBot(), now_utc=now)
        self.assertEqual(sent, 0)
        self.assertEqual(db.get_post(post_id)["status"], "failed")

    async def test_no_main_channel_marks_failed(self):
        db.remove_channel("main")
        post_id = self._post(STATUS_CONFIRMED, "2026-12-28 08:00:00", "#P5")
        now = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)
        sent = await process_due_posts(self.bot, now_utc=now)
        self.assertEqual(sent, 0)
        self.assertEqual(db.get_post(post_id)["status"], "failed")


if __name__ == "__main__":
    unittest.main()