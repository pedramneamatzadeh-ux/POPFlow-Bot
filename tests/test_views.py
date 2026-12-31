"""تست ویوها — متن و کیبورد همهٔ صفحه‌ها + سقف ۶۴ بایتی callback_data."""

import os
import sys
import tempfile
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bot.config import config  # noqa: E402
from bot.database import db  # noqa: E402
from bot import views  # noqa: E402

SAMPLE_POST = {
    "id": 1,
    "code": "#P20261228_1100",
    "anime_name": "Psycho-Pass",
    "season": "2",
    "part": "1",
    "episodes": "22",
    "summary": "خلاصهٔ داستان",
    "score": "8.6",
    "genres": "اکشن",
    "age_rating": "+16",
    "release_year": "2012",
    "release_season": "پاییز",
    "studio": "Production I.G",
    "status": "tentative",
    "tentative_at": "2026-12-28 08:00:00",
    "slot_date": "2026-12-28",
    "slot_time": "11:00",
    "confirmed_at": None,
    "published_at": None,
    "meta_status": "",
    "media_type": "copy",
    "photo_url": "",
    "buttons_json": "[]",
}


def _iter_buttons(markup):
    for row in markup.inline_keyboard:
        for button in row:
            yield button


class ViewTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_path = db.path
        self._orig_owner = config.OWNER_ID
        self._orig_admins = list(config.ADMIN_IDS)
        self._orig_test = config.TEST_CHANNEL
        self._orig_main = config.MAIN_CHANNEL
        self._orig_photo = config.PHOTO_CHANNEL

        config.OWNER_ID = 5240053330
        config.ADMIN_IDS = []
        config.TEST_CHANNEL = None
        config.MAIN_CHANNEL = None
        config.PHOTO_CHANNEL = None

        db.path = os.path.join(self._tmp.name, "popflow.db")
        db.init()
        db.set_channel("test", -100123, title="Test", username="")
        db.set_channel("main", -100999, title="Main", username="popanime")

    def tearDown(self) -> None:
        db.path = self._orig_path
        config.OWNER_ID = self._orig_owner
        config.ADMIN_IDS = self._orig_admins
        config.TEST_CHANNEL = self._orig_test
        config.MAIN_CHANNEL = self._orig_main
        config.PHOTO_CHANNEL = self._orig_photo
        self._tmp.cleanup()

    def _check_buttons(self, markup):
        for button in _iter_buttons(markup):
            if button.callback_data:
                self.assertLessEqual(
                    len(button.callback_data.encode("utf-8")),
                    64,
                    f"callback_data بیش از ۶۴ بایت: {button.callback_data}",
                )

    def test_new_post_view(self):
        text, markup = views.build_new_post_view(SAMPLE_POST)
        self.assertIn("پست جدید", text)
        self.assertIn("Psycho-Pass", text)
        self.assertIn("#P20261228_1100", text)
        self._check_buttons(markup)

    def test_posts_list_view(self):
        text, markup = views.build_posts_list_view([SAMPLE_POST], 0, 1, "all")
        self.assertIn("مدیریت پست‌ها", text)
        self._check_buttons(markup)

    def test_post_detail_view(self):
        text, markup = views.build_post_detail_view(SAMPLE_POST)
        self.assertIn("جزئیات پست", text)
        self.assertIn("زمان موقت", text)
        self._check_buttons(markup)

    def test_meta_view(self):
        text, markup = views.build_meta_view(SAMPLE_POST)
        self.assertIn("متادیتا", text)
        self._check_buttons(markup)
        text_edit, markup_edit = views.build_meta_view(SAMPLE_POST, edit_mode=True)
        labels = [b.text for b in _iter_buttons(markup_edit)]
        self.assertTrue(any("نام" in label for label in labels))
        self._check_buttons(markup_edit)

    def test_meta_view_bold_rules(self):
        """نام انیمه و استودیو بولد نشوند؛ سال و فصل انتشار بولد باشند."""
        text, _ = views.build_meta_view(SAMPLE_POST)
        self.assertIn("🎬 نام: Psycho-Pass", text)
        self.assertNotIn("<b>Psycho-Pass</b>", text)
        self.assertIn("🏢 استودیو: Production I.G", text)
        self.assertNotIn("<b>Production I.G</b>", text)
        self.assertIn("📅 سال انتشار: <b>2012</b>", text)
        self.assertIn("🌸 فصل انتشار: <b>پاییز</b>", text)

    def test_new_post_card_bold_rules(self):
        post = dict(SAMPLE_POST)
        post["tentative_at"] = None
        post["code"] = ""
        text, _ = views.build_new_post_view(post, free_slot_hint="۱۴۰۵/۱۰/۰۹ — ۱۴:۰۰")
        self.assertNotIn("<b>Psycho-Pass</b>", text)
        self.assertNotIn("<b>Production I.G</b>", text)
        self.assertIn("<b>پاییز</b>", text)
        self.assertIn("نزدیک‌ترین اسلات آزاد", text)

    def test_meta_edit_has_no_summary_button(self):
        text, markup = views.build_meta_view(SAMPLE_POST, edit_mode=True)
        callbacks = [
            b.callback_data for b in _iter_buttons(markup) if b.callback_data
        ]
        self.assertFalse([c for c in callbacks if c.endswith(":summary")])
        self.assertTrue(any(c.endswith(":studio") for c in callbacks))
        labels = [b.text for b in _iter_buttons(markup)]
        self.assertNotIn("📝 خلاصه داستان", labels)

    def test_schedule_views(self):
        from bot.services.sched import default_draft

        post = dict(SAMPLE_POST)
        draft = default_draft()
        for builder in (
            views.build_schedule_panel_view,
            views.build_schedule_month_view,
            views.build_schedule_hour_view,
            views.build_schedule_minute_view,
        ):
            text, markup = builder(post, draft)
            self.assertTrue(text)
            self._check_buttons(markup)
        for field in ("day", "year", "minute"):
            text, markup = views.build_schedule_prompt_view(post, draft, field)
            self.assertTrue(text)
            self._check_buttons(markup)
        text, markup = views.build_schedule_panel_view(post, draft, existing_iso="2027-01-05T07:30:00+00:00")
        self.assertIn("زمان\u200cبندی موقت", text)
        self.assertIn("زمان\u200cبندی نهایی", text)
        self.assertIn("انتخابی", text)
        self._check_buttons(markup)

    def test_buttons_views(self):
        post = dict(SAMPLE_POST)
        text, markup = views.build_buttons_view(post)
        self.assertIn("دکمه", text)
        self._check_buttons(markup)
        text, markup = views.build_button_inspector_view(post, 0)
        self.assertIn("دکمه", text)
        self._check_buttons(markup)

    def test_image_view(self):
        text, markup = views.build_image_view(SAMPLE_POST)
        self.assertIn("عکس", text)
        self._check_buttons(markup)

    def test_settings_views(self):
        for builder in (
            views.build_settings_view,
            views.build_settings_admins_view,
            views.build_settings_channels_view,
            views.build_settings_toggles_view,
            views.build_settings_slots_view,
            views.build_settings_api_view,
        ):
            text, markup = builder()
            self.assertTrue(text)
            self._check_buttons(markup)

    def test_confirm_views(self):
        for builder in (
            views.build_schedule_done_view,
            views.build_confirm_publish_view,
            views.build_cancel_confirm_view,
            views.build_delete_confirm_view,
        ):
            text, markup = builder(SAMPLE_POST)
            self.assertTrue(text)
            self._check_buttons(markup)


if __name__ == "__main__":
    unittest.main()