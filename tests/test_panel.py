"""تست پنل پینشدهٔ چنل تست (نمای هفتگی/روزانه و دکمهها)."""

import os
import sys
import tempfile
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))

from bot.config import config  # noqa: E402
from bot.constants import MAX_BUTTON_TEXT_LENGTH  # noqa: E402
from bot.database import db  # noqa: E402
from bot.services.channel_panel import (  # noqa: E402
    build_day_view,
    build_week_view,
    handle_panel_callback,
)
from fakes import (  # noqa: E402
    FakeChat,
    FakeContext,
    FakeMessage,
    FakeQuery,
    FakeUser,
    make_update,
)

OWNER = FakeUser(5240053330, "Owner")
PV_CHAT = FakeChat(5240053330, "private")
TEST_CHAT = FakeChat(-100123, "channel", title="Test", username="testch")


class PanelTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_path = db.path
        self._orig_owner = config.OWNER_ID
        self._orig_admins = list(config.ADMIN_IDS)
        self._orig_test = config.TEST_CHANNEL

        config.OWNER_ID = 5240053330
        config.ADMIN_IDS = []
        config.TEST_CHANNEL = None

        db.path = os.path.join(self._tmp.name, "popflow.db")
        db.init()
        db.set_channel("test", -100123, title="Test", username="testch")

        self.context = FakeContext()
        self.post_id = db.create_post(
            test_chat_id=-100123,
            test_msg_id=101,
            text="🎬 Anime One",
            anime_name="Anime One",
            created_by=5240053330,
        )
        db.set_tentative(
            self.post_id, "2026-12-28 08:00:00", "2026-12-28", "11:00", "#P20261228_1100"
        )
        db.confirm_post(self.post_id, "2026-12-27 10:00:00")

    def tearDown(self) -> None:
        db.path = self._orig_path
        config.OWNER_ID = self._orig_owner
        config.ADMIN_IDS = self._orig_admins
        config.TEST_CHANNEL = self._orig_test
        self._tmp.cleanup()

    # ------------------------------------------------------------------
    def _labels(self, markup):
        return [
            button.text
            for row in markup.inline_keyboard
            for button in row
        ]

    def test_week_view_has_day_buttons(self):
        text, markup = build_week_view()
        self.assertIn("پنل", text)
        labels = self._labels(markup)
        self.assertTrue(any(label.startswith("🔄") for label in labels))
        self.assertTrue(any("cp:d:" in b.callback_data for row in markup.inline_keyboard for b in row))

    def test_day_view_links_post(self):
        text, markup = build_day_view("2026-12-28")
        self.assertIn("#P20261228_1100", text)
        buttons = [b for row in markup.inline_keyboard for b in row]
        links = [b.url for b in buttons if b.url]
        self.assertEqual(links, ["https://t.me/testch/101"])

    def test_long_title_is_truncated_for_button(self):
        db.update_post(self.post_id, anime_name="یک نام خیلی خیلی طولانی برای انیمه که از سقف دکمه بیشتر است")
        text, markup = build_day_view("2026-12-28")
        buttons = [b for row in markup.inline_keyboard for b in row if b.url]
        self.assertTrue(buttons)
        self.assertLessEqual(len(buttons[0].text), MAX_BUTTON_TEXT_LENGTH)

    def test_empty_day_view(self):
        text, markup = build_day_view("2030-01-01")
        self.assertIn("پستی ثبت نشده", text)
        self._labels(markup)

    async def test_day_callback_edits_panel(self):
        query = FakeQuery("cp:d:2026-12-28", FakeMessage(900, TEST_CHAT))
        update = make_update(chat=TEST_CHAT, user=OWNER, query=query)
        await handle_panel_callback(update, self.context)

        self.assertEqual(len(query.edits), 1)
        text = query.edits[0][0]
        self.assertIn("#P20261228_1100", text)
        self.assertTrue(query.answers)

    async def test_week_callback(self):
        query = FakeQuery("cp:w", FakeMessage(900, TEST_CHAT))
        update = make_update(chat=TEST_CHAT, user=OWNER, query=query)
        await handle_panel_callback(update, self.context)
        self.assertEqual(len(query.edits), 1)

    async def test_non_admin_is_rejected(self):
        stranger = FakeUser(999, "Stranger")
        query = FakeQuery("cp:d:2026-12-28", FakeMessage(900, TEST_CHAT))
        update = make_update(chat=TEST_CHAT, user=stranger, query=query)
        await handle_panel_callback(update, self.context)
        self.assertTrue(query.answers)
        self.assertTrue(query.answers[-1][1])  # alert
        self.assertFalse(query.edits)


if __name__ == "__main__":
    unittest.main()