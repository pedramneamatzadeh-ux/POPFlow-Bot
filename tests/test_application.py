"""تست ساخت Application: همهٔ هندلرها و فیلترها باید بدون خطا ثبت شوند.

این تست جلوی خطاهایی مثل `filters.UpdateType.EDITED_CHANNEL_POSTS`
(نام اشتباه در python-telegram-bot) را می\u200cگیرد که فقط موقع اجرای واقعی
`main.py` پیدا می\u200cشدند.
"""

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from telegram.ext import Application, filters  # noqa: E402

from bot.application import build_application  # noqa: E402
from bot.config import config  # noqa: E402

DUMMY_TOKEN = "123456789:AAFakeTokenForTestsOnly_000000000000"


class ApplicationBuildTests(unittest.TestCase):
    def setUp(self) -> None:
        self._orig_token = config.BOT_TOKEN
        self._orig_owner = config.OWNER_ID
        config.BOT_TOKEN = DUMMY_TOKEN
        config.OWNER_ID = 5240053330

    def tearDown(self) -> None:
        config.BOT_TOKEN = self._orig_token
        config.OWNER_ID = self._orig_owner

    def test_build_application(self):
        application = build_application()
        self.assertIsInstance(application, Application)
        self.assertGreater(len(application.handlers[0]), 0)

    def test_every_filter_attribute_exists(self):
        """همهٔ صفت‌هایی که در کد استفاده می\u200cشوند باید در این نسخه موجود باشند."""
        self.assertTrue(hasattr(filters.UpdateType, "CHANNEL_POSTS"))
        self.assertTrue(hasattr(filters.UpdateType, "EDITED_CHANNEL_POST"))
        self.assertFalse(hasattr(filters.UpdateType, "EDITED_CHANNEL_POSTS"))
        for name in ("COMMAND", "TEXT", "PHOTO", "FORWARDED", "Regex"):
            self.assertTrue(hasattr(filters, name), name)
        for name in ("CHANNEL", "PRIVATE"):
            self.assertTrue(hasattr(filters.ChatType, name), name)

    def test_edit_handler_registered_with_channel_filter(self):
        application = build_application()
        edit_filters = [
            handler.filters
            for group in application.handlers.values()
            for handler in group
            if getattr(handler, "callback", None).__name__
            == "handle_channel_edit"
        ]
        self.assertTrue(edit_filters)
        # فیلتر باید شامل ویرایش پیام چنل باشد
        self.assertTrue(
            any("EDITED_CHANNEL_POST" in str(f) for f in edit_filters)
        )


if __name__ == "__main__":
    unittest.main()