"""تست لایهٔ دیتابیس."""

import os
import sys
import tempfile
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bot.config import config  # noqa: E402
from bot.constants import (  # noqa: E402
    STATUS_CONFIRMED,
    STATUS_PUBLISHED,
    STATUS_TENTATIVE,
)
from bot.database import db  # noqa: E402


class DatabaseTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_path = db.path
        self._orig_owner = config.OWNER_ID
        self._orig_admins = list(config.ADMIN_IDS)
        self._orig_test = config.TEST_CHANNEL
        self._orig_main = config.MAIN_CHANNEL
        self._orig_photo = config.PHOTO_CHANNEL
        self._orig_slots = list(config.DEFAULT_SLOTS)
        self._orig_auto = config.AUTO_ASSIGN_SLOT

        config.OWNER_ID = 5240053330
        config.ADMIN_IDS = []
        config.TEST_CHANNEL = None
        config.MAIN_CHANNEL = None
        config.PHOTO_CHANNEL = None

        db.path = os.path.join(self._tmp.name, "popflow.db")
        db.init()

    def tearDown(self) -> None:
        db.path = self._orig_path
        config.OWNER_ID = self._orig_owner
        config.ADMIN_IDS = self._orig_admins
        config.TEST_CHANNEL = self._orig_test
        config.MAIN_CHANNEL = self._orig_main
        config.PHOTO_CHANNEL = self._orig_photo
        config.DEFAULT_SLOTS = self._orig_slots
        config.AUTO_ASSIGN_SLOT = self._orig_auto
        self._tmp.cleanup()

    def _make_post(self, **kwargs) -> int:
        return db.create_post(
            test_chat_id=-100123,
            test_msg_id=kwargs.pop("test_msg_id", 1),
            text="🎬 Anime\n📺 فصل: 1",
            created_by=config.OWNER_ID,
            **kwargs,
        )

    # ------------------------------------------------------------------
    def test_create_and_get_post(self):
        post_id = self._make_post(anime_name="Anime", season="1")
        post = db.get_post(post_id)
        self.assertIsNotNone(post)
        self.assertEqual(post["anime_name"], "Anime")
        self.assertEqual(post["status"], "new")

    def test_post_by_test_message(self):
        post_id = self._make_post(test_msg_id=55, anime_name="X")
        post = db.get_post_by_test_message(-100123, 55)
        self.assertEqual(post["id"], post_id)

    def test_update_post_whitelist(self):
        post_id = self._make_post()
        db.update_post(post_id, anime_name="New", status="hacked")
        post = db.get_post(post_id)
        self.assertEqual(post["anime_name"], "New")
        self.assertEqual(post["status"], "new")

    def test_set_tentative_and_confirm(self):
        post_id = self._make_post()
        db.set_tentative(
            post_id,
            "2026-12-28 08:00:00",
            "2026-12-28",
            "11:00",
            "#P20261228_1100",
        )
        post = db.get_post(post_id)
        self.assertEqual(post["status"], STATUS_TENTATIVE)
        self.assertEqual(post["code"], "#P20261228_1100")

        self.assertTrue(db.confirm_post(post_id, "2026-12-27 10:00:00"))
        self.assertEqual(db.get_post(post_id)["status"], STATUS_CONFIRMED)

    def test_confirm_requires_tentative_time(self):
        post_id = self._make_post()
        self.assertFalse(db.confirm_post(post_id, "2026-12-27 10:00:00"))

    def test_due_posts_and_publish(self):
        first = self._make_post()
        second = self._make_post(test_msg_id=2)
        for post_id in (first, second):
            db.set_tentative(post_id, "2026-12-28 08:00:00", "2026-12-28", "11:00", f"#P{post_id}")
            db.confirm_post(post_id, "2026-12-27 10:00:00")

        due = db.list_due_posts("2026-12-28 08:00:00")
        self.assertEqual(len(due), 2)

        self.assertTrue(db.claim_post_for_publish(first))
        self.assertFalse(db.claim_post_for_publish(first))  # فقط یک‌بار
        db.mark_published(first, -100999, 777, "2026-12-28 08:00:01")
        self.assertEqual(db.get_post(first)["status"], STATUS_PUBLISHED)

        # پست منتشرشده دیگر در صف نیست
        self.assertEqual(len(db.list_due_posts("2026-12-28 08:00:00")), 1)

    def test_cancel_post(self):
        post_id = self._make_post()
        db.set_tentative(post_id, "2026-12-28 08:00:00", "2026-12-28", "11:00", "#P1")
        db.confirm_post(post_id, "2026-12-27 10:00:00")
        self.assertTrue(db.cancel_post(post_id))
        self.assertEqual(db.get_post(post_id)["status"], "cancelled")

    def test_code_uniqueness(self):
        first = self._make_post()
        db.set_tentative(first, "2026-12-28 08:00:00", "2026-12-28", "11:00", "#P20261228_1100")
        # «کد روی پست دیگری ثبت شده؟» — خود پست مستثنا می‌شود
        self.assertFalse(db.post_code_exists("#P20261228_1100", exclude_post_id=first))
        self.assertTrue(db.post_code_exists("#P20261228_1100", exclude_post_id=999))

    def test_post_at_slot(self):
        first = self._make_post()
        second = self._make_post(test_msg_id=2)
        db.set_tentative(first, "2026-12-28 08:00:00", "2026-12-28", "11:00", "#P20261228_1100")

        hit = db.post_at_slot("2026-12-28", "11:00")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["id"], first)
        # خودِ پست در جست‌وجوی خودش مانع نیست
        self.assertIsNone(db.post_at_slot("2026-12-28", "11:00", exclude_post_id=first))
        self.assertIsNone(db.post_at_slot("2026-12-28", "11:30"))

        # پست لغوشده جای ساعت را اشغال نمی‌کند
        db.cancel_post(first)
        self.assertIsNone(db.post_at_slot("2026-12-28", "11:00"))
        db.set_tentative(second, "2026-12-28 08:00:00", "2026-12-28", "11:00", "#P20261228_1100")
        self.assertIsNotNone(db.post_at_slot("2026-12-28", "11:00"))

    def test_occupied_slots(self):
        first = self._make_post()
        second = self._make_post(test_msg_id=2)
        db.set_tentative(first, "2026-12-28 08:00:00", "2026-12-28", "11:00", "#P1")
        db.set_tentative(second, "2026-12-28 08:00:00", "2026-12-28", "20:00", "#P2")
        self.assertEqual(set(db.occupied_slot_times("2026-12-28")), {"11:00", "20:00"})
        self.assertEqual(db.occupied_slot_times("2026-12-29"), [])

    def test_meta_upsert(self):
        meta_id, created = db.upsert_meta(
            "Psycho-Pass", "1", "",
            data={"score": "8.6", "genres": "اکشن"},
            post_id=1,
            approved_by=config.OWNER_ID,
        )
        self.assertTrue(created)
        meta_id2, created2 = db.upsert_meta(
            "Psycho-Pass", "1", "", data={"score": "9.0"}
        )
        self.assertFalse(created2)
        self.assertEqual(meta_id, meta_id2)
        stored = db.get_meta("Psycho-Pass", "1", "")
        self.assertEqual(stored["score"], "9.0")
        self.assertEqual(stored["genres"], "اکشن")

    def test_admins_and_config(self):
        self.assertTrue(db.add_admin(111, name="Ali", added_by=config.OWNER_ID))
        self.assertEqual(config.ADMIN_IDS, [111])
        self.assertFalse(db.add_admin(111))
        self.assertTrue(db.remove_admin(111))
        self.assertEqual(config.ADMIN_IDS, [])

    def test_channels(self):
        db.set_channel("test", -100123, title="Test", username="")
        db.set_channel("main", -100999, title="Main", username="popanime")
        self.assertEqual(db.channel_target("test"), -100123)
        self.assertEqual(config.TEST_CHANNEL, -100123)
        self.assertEqual(db.channel_username("main"), "popanime")
        db.remove_channel("main")
        self.assertIsNone(db.channel_target("main"))

    def test_bot_messages_and_inbox(self):
        db.remember_bot_message(-100123, 10, "dot")
        self.assertTrue(db.is_bot_message(-100123, 10))
        self.assertFalse(db.is_bot_message(-100123, 11))

        db.save_inbox(-100123, 20, "متن آزاد", "[]")
        inbox = db.get_inbox(-100123, 20)
        self.assertEqual(inbox["text"], "متن آزاد")
        self.assertEqual(db.count_inbox_unhandled(), 1)
        db.mark_inbox_handled(-100123, 20)
        self.assertEqual(db.count_inbox_unhandled(), 0)

    def test_settings_roundtrip(self):
        db.set_setting("auto_format", False)
        self.assertFalse(config.AUTO_FORMAT)
        db.set_setting("auto_format", True)
        self.assertTrue(config.AUTO_FORMAT)
        self.assertEqual(db.get_setting("auto_format"), True)


if __name__ == "__main__":
    unittest.main()