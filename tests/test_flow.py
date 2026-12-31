"""تست یکپارچهٔ جریان پست: چنل تست → پی‌وی → زمان‌بندی → تأیید."""

import os
import sys
import tempfile
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))

from bot.config import config  # noqa: E402
from bot.constants import (  # noqa: E402
    STATUS_CONFIRMED,
    STATUS_NEW,
    STATUS_TENTATIVE,
)
from bot.database import db  # noqa: E402
from bot.handlers.inputs import handle_text_input  # noqa: E402
from bot.handlers.posts import dispatch_callback  # noqa: E402
from bot.services.post_flow import handle_channel_edit, handle_channel_post  # noqa: E402
from bot.utils import py_index_to_utf16  # noqa: E402
from fakes import (  # noqa: E402
    FakeBot,
    FakeChat,
    FakeContext,
    FakeMessage,
    FakeQuery,
    FakeUser,
    make_update,
    py_entities,
)

POST_TEXT = """🎬 Psycho-Pass
📺 فصل: 2
🎞 پارت: 1
🔢 تعداد قسمت: 22
⭐ امتیاز: 8.6
🔞 رده سنی: +16
📅 سال انتشار: 2012
📝 خلاصه داستان:
در آینده‌ای نزدیک جامعه توسط سیستم Sibyl کنترل می‌شود.
"""

OWNER = FakeUser(5240053330, "Owner", "owner")
TEST_CHAT = FakeChat(-100123, "channel", title="Test", username="")
PV_CHAT = FakeChat(5240053330, "private")


class FlowTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_path = db.path
        self._orig_owner = config.OWNER_ID
        self._orig_admins = list(config.ADMIN_IDS)
        self._orig_test = config.TEST_CHANNEL
        self._orig_main = config.MAIN_CHANNEL
        self._orig_photo = config.PHOTO_CHANNEL
        self._orig_slots = list(config.DEFAULT_SLOTS)
        self._orig_auto_format = config.AUTO_FORMAT

        config.OWNER_ID = 5240053330
        config.ADMIN_IDS = []
        config.TEST_CHANNEL = None
        config.MAIN_CHANNEL = None
        config.PHOTO_CHANNEL = None
        config.AUTO_FORMAT = True

        db.path = os.path.join(self._tmp.name, "popflow.db")
        db.init()
        db.set_channel("test", -100123, title="Test", username="")
        db.set_channel("main", -100999, title="Main", username="popanime")

        self.bot = FakeBot()
        self.context = FakeContext(self.bot)

    def tearDown(self) -> None:
        db.path = self._orig_path
        config.OWNER_ID = self._orig_owner
        config.ADMIN_IDS = self._orig_admins
        config.TEST_CHANNEL = self._orig_test
        config.MAIN_CHANNEL = self._orig_main
        config.PHOTO_CHANNEL = self._orig_photo
        config.DEFAULT_SLOTS = self._orig_slots
        config.AUTO_FORMAT = self._orig_auto_format
        self._tmp.cleanup()

    # ------------------------------------------------------------------
    #  کمکی‌های پنل
    # ------------------------------------------------------------------
    async def _cb(self, data: str, message_id: int = 900):
        query = FakeQuery(data, FakeMessage(message_id, PV_CHAT))
        await dispatch_callback(
            make_update(chat=PV_CHAT, user=OWNER, query=query), self.context
        )
        return query

    async def _text(self, text: str, message_id: int = 901):
        message = FakeMessage(message_id, PV_CHAT, text=text)
        await handle_text_input(
            make_update(message=message, chat=PV_CHAT, user=OWNER), self.context
        )
        return message

    async def _schedule_to(
        self,
        post_id: int,
        year: int,
        month: int,
        day: int,
        hour: int,
        minute: int,
        *,
        final: bool = False,
    ):
        """از طریق پنل زمان‌بندی (POPIC) زمان را تنظیم و ثبت می‌کند."""
        await self._cb(f"ps:{post_id}")
        await self._cb(f"psy:{post_id}")
        await self._text(str(year))
        await self._cb(f"psm:{post_id}:{month}")
        await self._cb(f"psd:{post_id}")
        await self._text(str(day))
        await self._cb(f"psh:{post_id}:{hour}")
        await self._cb(f"psn:{post_id}:{minute}")
        return await self._cb(f"ps{'b' if final else 'a'}:{post_id}")

    # ------------------------------------------------------------------
    async def test_new_post_creates_record_formats_and_notifies(self):
        message = FakeMessage(101, TEST_CHAT, text=POST_TEXT)
        update = make_update(message=message, chat=TEST_CHAT, user=None)
        await handle_channel_post(update, self.context)

        post = db.get_post_by_test_message(-100123, 101)
        self.assertIsNotNone(post)
        self.assertEqual(post["anime_name"], "Psycho-Pass")
        self.assertEqual(post["season"], "2")
        self.assertEqual(post["score"], "8.6")

        # ویرایش خودکار روی پیام چنل تست
        edits = self.bot.calls_of("edit_message_text")
        post_edits = [e for e in edits if e.get("message_id") == 101]
        self.assertEqual(len(post_edits), 1)
        self.assertTrue(post_edits[0].get("entities"))

        # نقطهٔ بعد از پست: بدون هیچ زمان‌بندی خودکاری، همان «•» می‌ماند
        dot_calls = [
            call for call in self.bot.calls_of("send_message")
            if call.get("chat_id") == -100123 and call.get("text") == "•"
        ]
        self.assertEqual(len(dot_calls), 1)

        post = db.get_post(post["id"])
        self.assertEqual(post["status"], STATUS_NEW)
        self.assertEqual(post["code"], "")
        self.assertFalse(post["tentative_at"])
        self.assertTrue(post["dot_msg_id"])

        dot_edits = [
            e for e in edits if e.get("message_id") == post["dot_msg_id"]
        ]
        self.assertEqual(dot_edits, [], "تا زمان‌بندی دستی، نقطهٔ زیر پست نباید عوض شود")

        # اطلاع‌رسانی در پی‌وی مالک + پیشنهاد نزدیک‌ترین اسلات آزاد
        pv_messages = [
            call for call in self.bot.calls_of("send_message")
            if call.get("chat_id") == 5240053330
        ]
        self.assertGreaterEqual(len(pv_messages), 1)
        self.assertIn("پست جدید", pv_messages[0]["text"])
        self.assertIn("نزدیک‌ترین اسلات آزاد", pv_messages[0]["text"])

    async def test_model1_post_with_download_box_is_still_a_post(self):
        """مدل ۱ (با باکس دانلود) هم پست است و همان تغییرات رویش اعمال میشود."""
        text = (
            "⛩ Anime: Tougen Anki\n\n"
            "📌 نام انگلیسی: Tougen Anki\n"
            "📌 نام فارسی: توگن آنکی\n"
            "――――――――――――\n"
            "🏵 فصل: 1\n"
            "✨ تعداد قسمت: 12\n"
            "🕯 وضعیت: پایان یافته\n"
            "🎭 ژانر: #اکشن #فانتزی\n\n"
            "🟩 اطلاعات تکمیلی 🟩\n"
            "――――――――――――\n"
            "⏱️ زمان: هر قسمت 24 دقیقه\n"
            "👥 رده سنی: +16\n"
            "📍 ساخت: ژاپن\n"
            "💬 زبان: ژاپنی\n"
            "⭐️ امتیاز: 8.1\n"
            "🍀 سال انتشار: 2024 Spring\n"
            "🤝 استودیو سازنده: Studio X\n\n"
            "🧧 خلاصه داستان ( کلیک کنید )\n\n"
            "📥 Box Download\n"
            "––––––––––––––––––\n"
            "🚩 Ep 01 ~ 12 [ 480p | 720p | 1080p ]\n\n"
            "🌸 @POPAnimes\n"
            "🏷 #Tougen_Anki #توگن_آنکی\n"
        )
        message = FakeMessage(303, TEST_CHAT, text=text)
        update = make_update(message=message, chat=TEST_CHAT, user=None)
        await handle_channel_post(update, self.context)

        post = db.get_post_by_test_message(-100123, 303)
        self.assertIsNotNone(post, "پست مدل ۱ هم باید پست حساب شود")
        self.assertEqual(post["anime_name"], "Tougen Anki")
        self.assertEqual(post["season"], "1")
        self.assertEqual(post["episodes"], "12")
        self.assertEqual(post["release_year"], "2024")
        self.assertEqual(post["release_season"], "بهار")
        # خلاصه/امضا/باکس دانلود در متادیتا قورت داده نشوند
        self.assertEqual(post["summary"], "")
        self.assertNotIn("Box Download", post["summary"])

        edits = self.bot.calls_of("edit_message_text")
        post_edits = [e for e in edits if e.get("message_id") == 303]
        self.assertEqual(len(post_edits), 1)
        new_entities = py_entities(text, post_edits[0]["entities"])
        bold = [e for e in new_entities if e["type"] == "bold"]
        self.assertTrue(bold, "مقادیر باید بولد شوند")
        quotes = [
            text[e["offset"]:e["offset"] + e["length"]]
            for e in new_entities
            if e["type"] == "blockquote"
        ]
        self.assertEqual(len(quotes), 1)
        self.assertTrue(quotes[0].startswith("🧧 خلاصه داستان"))
        # خطوط باکس دانلود نباید بولد/نقلقول شوند
        for chunk in ("📥 Box Download", "🚩 Ep 01 ~ 12"):
            self.assertFalse(any(chunk in q for q in quotes))
        self.assertFalse(
            any(
                "Box Download" in text[e["offset"]:e["offset"] + e["length"]]
                for e in new_entities
            )
        )

    async def test_raw_markdown_is_cleaned_and_formatted(self):
        """اگر پست با مارکداون خام بیاید، ستاره‌ها حذف و به بولد درست تبدیل شوند."""
        text = (
            "**⛩ Anime: Tougen Anki**\n\n"
            "📌 نام انگلیسی: Tougen Anki\n"
            "📌 نام فارسی: توگن آنکی\n"
            "――――――――――――\n"
            "🏵 فصل: 1\n"
            "✨ تعداد قسمت: 12\n"
            "🕯 وضعیت: پایان یافته\n"
            "🎭 ژانر: #اکشن\n\n"
            "🟩 اطلاعات تکمیلی 🟩\n"
            "――――――――――――\n"
            "⏱️ زمان: هر قسمت 24 دقیقه\n"
            "👥 رده سنی: +16\n"
            "📍 ساخت: ژاپن\n"
            "💬 زبان: ژاپنی\n"
            "⭐️ امتیاز: 8.1\n"
            "**🍀 سال انتشار: 2024 Spring**\n"
            "🤝 استودیو سازنده: Studio X\n\n"
            "> 🧧 خلاصه داستان ( [کلیک کنید](https://t.me/x/1) )\n\n"
            "🌸 @POPAnimes\n"
            "🏷 #Tougen_Anki\n"
        )
        message = FakeMessage(505, TEST_CHAT, text=text)
        update = make_update(message=message, chat=TEST_CHAT, user=None)
        await handle_channel_post(update, self.context)

        edits = self.bot.calls_of("edit_message_text")
        post_edits = [e for e in edits if e.get("message_id") == 505]
        self.assertEqual(len(post_edits), 1)
        new_text = post_edits[0]["text"]
        self.assertNotIn("**", new_text)
        self.assertNotIn("> ", new_text)
        self.assertIn("کلیک کنید", new_text)

        new_entities = py_entities(new_text, post_edits[0]["entities"])
        bold = [
            new_text[e["offset"]:e["offset"] + e["length"]]
            for e in new_entities
            if e["type"] == "bold"
        ]
        self.assertIn("2024 Spring", bold)
        self.assertNotIn("🍀 سال انتشار", bold)
        self.assertNotIn("⛩ Anime: Tougen Anki", bold)

        links = [e for e in new_entities if e["type"] == "text_link"]
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0].get("url", ""), "https://t.me/x/1")

        quotes = [
            new_text[e["offset"]:e["offset"] + e["length"]]
            for e in new_entities
            if e["type"] == "blockquote"
        ]
        self.assertEqual(len(quotes), 1)
        self.assertTrue(quotes[0].startswith("🧧 خلاصه داستان"))

        # متن تمیزشده در دیتابیس هم ذخیره شود
        post = db.get_post_by_test_message(-100123, 505)
        self.assertNotIn("**", post["text"])
        self.assertEqual(post["anime_name"], "Tougen Anki")

    async def test_wrong_existing_entities_are_cleaned_up(self):
        """اگر پست از قبل بولد/نقل‌قول نادرست داشته باشد، ربات درستش می‌کند."""
        text = (
            "⛩ Anime: Tougen Anki\n\n"
            "📌 نام انگلیسی: Tougen Anki\n"
            "📌 نام فارسی: توگن آنکی\n"
            "――――――――――――\n"
            "🏵 فصل: 1\n"
            "✨ تعداد قسمت: 12\n"
            "🕯 وضعیت: پایان یافته\n"
            "🎭 ژانر: #اکشن\n\n"
            "🟩 اطلاعات تکمیلی 🟩\n"
            "――――――――――――\n"
            "⏱️ زمان: هر قسمت 24 دقیقه\n"
            "👥 رده سنی: +16\n"
            "📍 ساخت: ژاپن\n"
            "💬 زبان: ژاپنی\n"
            "⭐️ امتیاز: 8.1\n"
            "🍀 سال انتشار: 2024 Spring\n"
            "🤝 استودیو سازنده: Studio X\n\n"
            "🧧 خلاصه داستان ( کلیک کنید )\n\n"
            "🌸 @POPAnimes\n"
            "🏷 #Tougen_Anki\n"
        )
        year_line = "🍀 سال انتشار: 2024 Spring"
        year_offset = text.index(year_line)
        summary_offset = text.index("🧧 خلاصه")
        existing = [
            # هوش مصنوعی کل خط سال انتشار را بولد کرده بود
            {"type": "bold", "offset": year_offset, "length": len(year_line)},
            # و نقل‌قول را تا آخر پیام کشیده بود (شامل خط استودیو و امضا)
            {"type": "blockquote", "offset": summary_offset, "length": len(text) - summary_offset},
        ]
        message = FakeMessage(404, TEST_CHAT, text=text, entities=existing)
        update = make_update(message=message, chat=TEST_CHAT, user=None)
        await handle_channel_post(update, self.context)

        edits = self.bot.calls_of("edit_message_text")
        post_edits = [e for e in edits if e.get("message_id") == 404]
        self.assertEqual(len(post_edits), 1, "ربات باید پیام را ادیت کند")
        new_entities = py_entities(text, post_edits[0]["entities"])
        bold = [
            text[e["offset"]:e["offset"] + e["length"]]
            for e in new_entities
            if e["type"] == "bold"
        ]
        self.assertIn("2024 Spring", bold)
        self.assertNotIn("🍀 سال انتشار", bold)
        quotes = [
            text[e["offset"]:e["offset"] + e["length"]]
            for e in new_entities
            if e["type"] == "blockquote"
        ]
        self.assertEqual(len(quotes), 1)
        self.assertNotIn("Studio X", quotes[0])
        self.assertNotIn("POPAnimes", quotes[0])

    async def test_telegram_utf16_offsets_match_the_right_substrings(self):
        """ریگرسیون: آفست‌های تلگرام UTF-16 است؛ ایموجی‌ها نباید بولد را جابه‌جا کنند.

        پست واقعیِ چنل تست (Strike the Blood Final) — قبلاً به‌خاطر ایموجی‌ها، بولد
        روی «ل» از «فصل» می‌افتاد به‌جای «5».
        """
        text = (
            "⛩ Anime: Strike the Blood Final\n\n"
            "📌 نام انگلیسی: Strike the Blood Final\n"
            "📌 نام فارسی: استرایک د بلاد: پایان\n"
            "――――――――――――\n"
            "🏵 فصل: 5\n"
            "✨ تعداد قسمت: 4\n"
            "🕯 وضعیت: پایان یافته\n"
            "🎭 ژانر: #اکشن #فانتزی #ایچی #حرمسرا #مدرسه_ای #فانتزی_شهری #خون_آشام\n\n"
            "🟩 اطلاعات تکمیلی 🟩\n"
            "――――――――――――\n"
            "⏱️ زمان: هر قسمت 26 دقیقه\n"
            "👥 رده سنی: +17\n"
            "📍 ساخت: ژاپن\n"
            "💬 زبان: ژاپنی\n"
            "⭐️ امتیاز: 6.90\n"
            "☃️ سال انتشار: 2022 Winter\n"
            "🤝 استودیو سازنده: Connect\n\n"
            "🧧 خلاصه داستان ( کلیک کنید )\n\n"
            "❗️| این انیمه حاوی صحنه هایی است که برای تمام سنین مناسب نمی باشد.\n\n"
            "🌸 @POPAnimes\n"
            "🏷 #Strike_the_Blood #استرایک_د_بلاد\n"
        )
        message = FakeMessage(606, TEST_CHAT, text=text)
        update = make_update(message=message, chat=TEST_CHAT, user=None)
        await handle_channel_post(update, self.context)

        edits = self.bot.calls_of("edit_message_text")
        post_edits = [e for e in edits if e.get("message_id") == 606]
        self.assertEqual(len(post_edits), 1)

        sent = post_edits[0]["entities"]
        # آفست‌های ارسال‌شده باید UTF-16 باشند، نه ایندکس پایتون
        self.assertTrue(
            any(
                py_index_to_utf16(text, e.offset) != e.offset
                for e in sent
            ),
            "آفست‌های ارسالی باید به UTF-16 تبدیل شده باشند",
        )

        decoded = py_entities(text, sent)
        bold = {
            text[e["offset"]:e["offset"] + e["length"]]
            for e in decoded
            if e["type"] == "bold"
        }
        self.assertEqual(bold, {"5", "4", "26", "+17", "6.90", "2022 Winter"})

        quotes = [
            text[e["offset"]:e["offset"] + e["length"]]
            for e in decoded
            if e["type"] == "blockquote"
        ]
        self.assertEqual(len(quotes), 2)
        self.assertTrue(quotes[0].startswith("🧧 خلاصه داستان"))
        self.assertTrue(quotes[1].startswith("❗️|"))
        self.assertNotIn("POPAnimes", quotes[1])
        self.assertNotIn("Studio", "".join(quotes))

        # هر entity باید دقیقاً روی همان زیررشته بنشیند (نه روی برچسب)
        for entity in decoded:
            chunk = text[entity["offset"]:entity["offset"] + entity["length"]]
            if entity["type"] == "bold":
                self.assertNotIn("فصل", chunk)
                self.assertNotIn("سال انتشار", chunk)
                self.assertNotIn("استودیو", chunk)

    async def test_non_post_message_goes_to_inbox(self):
        message = FakeMessage(202, TEST_CHAT, text="سلام، این یک متن عمومی است")
        update = make_update(message=message, chat=TEST_CHAT, user=None)
        await handle_channel_post(update, self.context)

        self.assertIsNone(db.get_post_by_test_message(-100123, 202))
        self.assertIsNotNone(db.get_inbox(-100123, 202))
        pv_messages = [
            call for call in self.bot.calls_of("send_message")
            if call.get("chat_id") == 5240053330
        ]
        self.assertTrue(pv_messages)
        markup = pv_messages[0].get("reply_markup")
        labels = [
            b.callback_data
            for row in markup.inline_keyboard
            for b in row
            if b.callback_data
        ]
        self.assertIn("np_reg:-100123:202", labels)

    async def test_bot_own_messages_ignored(self):
        db.remember_bot_message(-100123, 303, "dot")
        message = FakeMessage(303, TEST_CHAT, text=POST_TEXT)
        update = make_update(message=message, chat=TEST_CHAT, user=None)
        await handle_channel_post(update, self.context)
        self.assertIsNone(db.get_post_by_test_message(-100123, 303))

    async def test_register_non_post_from_inbox(self):
        db.save_inbox(-100123, 404, POST_TEXT, "[]")
        query = FakeQuery("np_reg:-100123:404", FakeMessage(900, PV_CHAT))
        update = make_update(chat=PV_CHAT, user=OWNER, query=query)
        await dispatch_callback(update, self.context)

        post = db.get_post_by_test_message(-100123, 404)
        self.assertIsNotNone(post)
        self.assertEqual(post["anime_name"], "Psycho-Pass")
        self.assertTrue(db.get_inbox(-100123, 404)["handled"])

    # ------------------------------------------------------------------
    async def test_schedule_flow_tentative_then_confirm(self):
        post_id = db.create_post(
            test_chat_id=-100123,
            test_msg_id=101,
            text=POST_TEXT,
            anime_name="Psycho-Pass",
            created_by=5240053330,
        )

        # پنل POPIC: پیش‌فرض «همین الان» است
        panel = await self._cb(f"ps:{post_id}")
        self.assertIn("زمان‌بندی", panel.edits[-1][0])
        self.assertIn("زمان انتخابی", panel.edits[-1][0])

        # سال ← ماه ← روز ← ساعت ← دقیقه ← ثبت موقت
        await self._schedule_to(post_id, 2027, 1, 5, 11, 0)

        post = db.get_post(post_id)
        self.assertEqual(post["status"], STATUS_TENTATIVE)
        self.assertEqual(post["slot_date"], "2027-01-05")
        self.assertEqual(post["slot_time"], "11:00")
        self.assertEqual(post["code"], "#P20270105_1100")

        # تأیید نهایی
        await self._cb(f"pcf:{post_id}")
        await self._cb(f"pcfy:{post_id}")
        self.assertEqual(db.get_post(post_id)["status"], STATUS_CONFIRMED)

    async def test_schedule_final_button_confirms_in_one_step(self):
        post_id = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            anime_name="Psycho-Pass", created_by=5240053330,
        )
        await self._schedule_to(post_id, 2027, 1, 5, 11, 0, final=True)
        post = db.get_post(post_id)
        self.assertEqual(post["status"], STATUS_CONFIRMED)
        self.assertEqual(post["slot_time"], "11:00")

    async def test_schedule_clear_removes_time_and_resets_dot(self):
        post_id = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            anime_name="Psycho-Pass", created_by=5240053330,
        )
        await self._schedule_to(post_id, 2027, 1, 5, 11, 0)
        self.assertEqual(db.get_post(post_id)["code"], "#P20270105_1100")
        await self._cb(f"psc:{post_id}")
        post = db.get_post(post_id)
        self.assertEqual(post["status"], STATUS_NEW)
        self.assertEqual(post["code"], "")
        self.assertFalse(post["tentative_at"])

    async def test_past_schedule_is_rejected(self):
        from bot.services.sched import set_draft

        post_id = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            created_by=5240053330,
        )
        await self._cb(f"ps:{post_id}")
        set_draft(self.context, post_id, year=2020, month=1, day=1, hour=11, minute=0)
        query = await self._cb(f"psa:{post_id}")
        post = db.get_post(post_id)
        self.assertEqual(post["status"], "new")
        self.assertEqual(post["code"], "")
        self.assertTrue(query.answers and query.answers[-1][1])  # alert

    async def test_schedule_year_input_rejects_old_year(self):
        post_id = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            created_by=5240053330,
        )
        await self._cb(f"ps:{post_id}")
        await self._cb(f"psy:{post_id}")
        self.assertEqual(self.context.user_data["flow"]["kind"], "sched_year")
        await self._text("2020")
        self.assertEqual(self.context.user_data["flow"]["kind"], "sched_year")
        draft = self.context.user_data["sched"]
        self.assertGreaterEqual(draft["year"], 2026)

    async def test_custom_minute_flow(self):
        from bot.services.sched import set_draft

        post_id = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            created_by=5240053330,
        )
        await self._cb(f"ps:{post_id}")
        set_draft(self.context, post_id, year=2027, month=1, day=5, hour=11, minute=0)
        await self._cb(f"psu:{post_id}")
        self.assertEqual(self.context.user_data["flow"]["kind"], "sched_minute")

        await self._text("30")
        self.assertNotIn("flow", self.context.user_data)
        await self._cb(f"psa:{post_id}")

        post = db.get_post(post_id)
        self.assertEqual(post["slot_time"], "11:30")
        self.assertEqual(post["code"], "#P20270105_1130")

    # ------------------------------------------------------------------
    async def test_button_flow(self):
        post_id = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            created_by=5240053330,
        )

        # افزودن دکمهٔ لینک‌دار
        query = FakeQuery(f"pbt:{post_id}:url", FakeMessage(900, PV_CHAT))
        await dispatch_callback(make_update(chat=PV_CHAT, user=OWNER, query=query), self.context)
        self.assertEqual(self.context.user_data["flow"]["kind"], "btn_text")

        message = FakeMessage(901, PV_CHAT, text="مشاهده")
        await handle_text_input(make_update(message=message, chat=PV_CHAT, user=OWNER), self.context)
        self.assertEqual(self.context.user_data["flow"]["kind"], "btn_value")

        message = FakeMessage(902, PV_CHAT, text="https://t.me/popanime/123")
        await handle_text_input(make_update(message=message, chat=PV_CHAT, user=OWNER), self.context)

        from bot.services.buttons import deserialize_buttons

        buttons = deserialize_buttons(db.get_post(post_id)["buttons_json"])
        self.assertEqual(len(buttons), 1)
        self.assertEqual(buttons[0]["text"], "مشاهده")
        self.assertEqual(buttons[0]["url"], "https://t.me/popanime/123")
        self.assertNotIn("flow", self.context.user_data)

    async def _add_url_button(self, post_id: int, label: str, url: str):
        await self._cb(f"pbt:{post_id}:url")
        await self._text(label)
        await self._text(url)

    def _buttons(self, post_id: int):
        from bot.services.buttons import deserialize_buttons

        return deserialize_buttons(db.get_post(post_id)["buttons_json"])

    async def test_buttons_panel_uses_stable_uids(self):
        post_id = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            created_by=5240053330,
        )
        await self._add_url_button(post_id, "دانلود", "https://t.me/popanime/1")
        await self._add_url_button(post_id, "پخش", "https://t.me/popanime/2")

        buttons = self._buttons(post_id)
        self.assertTrue(all(b.get("uid") for b in buttons))
        self.assertNotEqual(buttons[0]["uid"], buttons[1]["uid"])

        # دکمه‌های پنل باید با شناسه ساخته شوند، نه با ایندکس لیست
        query = await self._cb(f"pb:{post_id}")
        markup = query.edits[-1][1]
        keys = [
            str(row[0].callback_data).split(":")[-1]
            for row in markup.inline_keyboard
            if str(row[0].callback_data).startswith("pbi:")
        ]
        self.assertEqual(keys, [buttons[0]["uid"], buttons[1]["uid"]])

    async def test_move_lower_button_up_keeps_its_identity(self):
        """باگ POPIC: جابه‌جایی دکمهٔ پایین به بالا، دکمهٔ بالایی را رنگی می‌کرد."""
        post_id = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            created_by=5240053330,
        )
        await self._add_url_button(post_id, "بالا", "https://t.me/popanime/1")
        await self._add_url_button(post_id, "پایین", "https://t.me/popanime/2")

        buttons = self._buttons(post_id)
        lower_uid = buttons[1]["uid"]
        upper_uid = buttons[0]["uid"]

        # پنل دکمه‌ها ← دکمهٔ پایین ← «ردیف بالا»
        await self._cb(f"pb:{post_id}")
        await self._cb(f"pbi:{post_id}:{lower_uid}")
        await self._cb(f"pbm:{post_id}:{lower_uid}:up")

        buttons = self._buttons(post_id)
        self.assertEqual([b["text"] for b in buttons], ["پایین", "بالا"])
        self.assertEqual(buttons[0]["uid"], lower_uid)

        # همان دکمه رنگی می‌شود، نه دکمهٔ بالایی
        await self._cb(f"pbs:{post_id}:{lower_uid}:danger")
        buttons = self._buttons(post_id)
        by_uid = {b["uid"]: b for b in buttons}
        self.assertEqual(by_uid[lower_uid]["style"], "danger")
        self.assertIsNone(by_uid[upper_uid]["style"])

    async def test_move_between_rows_keeps_its_identity(self):
        post_id = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            created_by=5240053330,
        )
        await self._add_url_button(post_id, "الف", "https://t.me/popanime/1")
        await self._add_url_button(post_id, "ب", "https://t.me/popanime/2")
        await self._add_url_button(post_id, "ج", "https://t.me/popanime/3")

        buttons = self._buttons(post_id)
        target = buttons[2]["uid"]
        # دکمهٔ سوم را «ردیف جدا» کن، بعد رنگش کن
        await self._cb(f"pbm:{post_id}:{target}:new_row")
        buttons = self._buttons(post_id)
        self.assertEqual(buttons[2]["row"], 2)
        await self._cb(f"pbs:{post_id}:{target}:primary")
        buttons = self._buttons(post_id)
        self.assertEqual([b["style"] for b in buttons], [None, None, "primary"])

    async def test_unknown_button_key_is_rejected(self):
        post_id = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            created_by=5240053330,
        )
        await self._add_url_button(post_id, "الف", "https://t.me/popanime/1")
        query = await self._cb(f"pbi:{post_id}:u_deadbeef")
        self.assertTrue(query.answers and query.answers[-1][1])

    async def test_image_link_flow(self):
        post_id = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            created_by=5240053330,
        )
        query = FakeQuery(f"pia:{post_id}", FakeMessage(900, PV_CHAT))
        await dispatch_callback(make_update(chat=PV_CHAT, user=OWNER, query=query), self.context)
        self.assertEqual(self.context.user_data["flow"]["kind"], "image_link")

        message = FakeMessage(901, PV_CHAT, text="https://t.me/popphotos/55")
        await handle_text_input(make_update(message=message, chat=PV_CHAT, user=OWNER), self.context)
        post = db.get_post(post_id)
        self.assertEqual(post["photo_url"], "https://t.me/popphotos/55")
        self.assertEqual(post["media_type"], "link")

    async def test_metadata_approve_flow(self):
        post_id = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            anime_name="Psycho-Pass", season="2", score="8.6",
            age_rating="+16", release_year="2012", studio="Production I.G",
            created_by=5240053330,
        )
        query = FakeQuery(f"pxa:{post_id}", FakeMessage(900, PV_CHAT))
        await dispatch_callback(make_update(chat=PV_CHAT, user=OWNER, query=query), self.context)

        post = db.get_post(post_id)
        self.assertEqual(post["meta_status"], "approved")
        meta = db.get_meta("Psycho-Pass", "2", "")
        self.assertIsNotNone(meta)
        self.assertEqual(meta["score"], "8.6")
        self.assertEqual(meta["studio"], "Production I.G")

    async def test_editing_text_after_confirm_revokes_approval(self):
        post_id = db.create_post(
            test_chat_id=-100123,
            test_msg_id=101,
            text=POST_TEXT,
            anime_name="Psycho-Pass",
            created_by=5240053330,
        )
        db.set_tentative(post_id, "2027-01-05 11:00:00", "2027-01-05", "11:00", "#P20270105_1100")
        db.confirm_post(post_id, "2027-01-01 10:00:00")
        self.assertEqual(db.get_post(post_id)["status"], STATUS_CONFIRMED)

        edited = FakeMessage(101, TEST_CHAT, text=POST_TEXT + "\nمتن اضافه")
        update = make_update(message=edited, chat=TEST_CHAT, user=None)
        update.edited_channel_post = edited
        await handle_channel_edit(update, self.context)

        post = db.get_post(post_id)
        self.assertEqual(post["status"], STATUS_TENTATIVE)
        self.assertEqual(post["code"], "#P20270105_1100")
        pv_messages = [
            call for call in self.bot.calls_of("send_message")
            if call.get("chat_id") == 5240053330
        ]
        self.assertTrue(any("ویرایش شد" in m["text"] for m in pv_messages))

    async def test_bot_format_edit_does_not_revoke_approval(self):
        post_id = db.create_post(
            test_chat_id=-100123,
            test_msg_id=101,
            text=POST_TEXT,
            anime_name="Psycho-Pass",
            created_by=5240053330,
        )
        db.set_tentative(post_id, "2027-01-05 11:00:00", "2027-01-05", "11:00", "#P20270105_1100")
        db.confirm_post(post_id, "2027-01-01 10:00:00")

        # ویرایش ربات فقط entity اضافه می‌کند و متن را عوض نمی‌کند
        edited = FakeMessage(101, TEST_CHAT, text=POST_TEXT, entities=[("bold", 0, 4)])
        update = make_update(message=edited, chat=TEST_CHAT, user=None)
        update.edited_channel_post = edited
        await handle_channel_edit(update, self.context)
        self.assertEqual(db.get_post(post_id)["status"], STATUS_CONFIRMED)

    async def test_metadata_edit_is_not_overwritten_by_channel_edit(self):
        post_id = db.create_post(
            test_chat_id=-100123,
            test_msg_id=101,
            text=POST_TEXT,
            anime_name="Psycho-Pass",
            score="8.6",
            created_by=5240053330,
        )
        db.update_post(post_id, score="9.9", meta_status="approved")

        edited = FakeMessage(101, TEST_CHAT, text=POST_TEXT + "\nمتن اضافه")
        update = make_update(message=edited, chat=TEST_CHAT, user=None)
        update.edited_channel_post = edited
        await handle_channel_edit(update, self.context)
        self.assertEqual(db.get_post(post_id)["score"], "9.9")

    async def test_cancel_flow_returns_to_panel(self):
        post_id = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            anime_name="Psycho-Pass", created_by=5240053330,
        )
        # پنل متادیتا باز است و ادمین وارد ویرایش یک فیلد شده
        query = FakeQuery(f"px:{post_id}", FakeMessage(900, PV_CHAT))
        await dispatch_callback(make_update(chat=PV_CHAT, user=OWNER, query=query), self.context)
        panel_id = self.context.user_data.get("pv_panel_msg")
        self.assertTrue(panel_id)

        query = FakeQuery(f"pxe:{post_id}:studio", FakeMessage(900, PV_CHAT))
        await dispatch_callback(make_update(chat=PV_CHAT, user=OWNER, query=query), self.context)
        self.assertEqual(self.context.user_data["flow"]["kind"], "meta_edit")
        # راهنما داخل همان پیام پنل ویرایش شد، نه پیام تازه
        self.assertTrue(query.edits)
        self.assertEqual(
            [c for c in self.bot.calls_of("send_message") if c.get("chat_id") == PV_CHAT.id],
            [],
        )

        # انصراف: فلو پاک شود و پنل به کارت متادیتا برگردد
        cancel = FakeQuery("flow:cancel", FakeMessage(900, PV_CHAT))
        await dispatch_callback(make_update(chat=PV_CHAT, user=OWNER, query=cancel), self.context)

        self.assertNotIn("flow", self.context.user_data)
        edits = [
            call for call in self.bot.calls_of("edit_message_text")
            if call.get("message_id") == panel_id
        ]
        self.assertTrue(edits)
        self.assertIn("متادیتا", edits[-1]["text"])

    async def test_cancel_flow_without_post(self):
        self.context.user_data["flow"] = {"kind": "manual_post"}
        prompt = FakeMessage(902, PV_CHAT)
        cancel = FakeQuery("flow:cancel", prompt)
        await dispatch_callback(make_update(chat=PV_CHAT, user=OWNER, query=cancel), self.context)
        self.assertNotIn("flow", self.context.user_data)
        self.assertTrue(prompt.deleted)

    async def test_stray_text_is_ignored(self):
        message = FakeMessage(901, PV_CHAT, text="سلام، یه متن بی‌ربط")
        await handle_text_input(
            make_update(message=message, chat=PV_CHAT, user=OWNER), self.context
        )
        self.assertEqual(message.replies, [])
        self.assertEqual(
            [c for c in self.bot.calls_of("send_message") if c.get("chat_id") == PV_CHAT.id],
            [],
        )

    async def test_dot_becomes_code_only_after_manual_schedule(self):
        message = FakeMessage(101, TEST_CHAT, text=POST_TEXT)
        await handle_channel_post(
            make_update(message=message, chat=TEST_CHAT, user=None), self.context
        )
        post = db.get_post_by_test_message(-100123, 101)
        self.assertEqual(post["status"], STATUS_NEW)
        self.assertEqual(post["code"], "")

        # زمان‌بندی موقت دستی ← نقطه به شناسه تبدیل می‌شود
        await self._schedule_to(post["id"], 2027, 1, 5, 11, 0)
        post = db.get_post(post["id"])
        self.assertEqual(post["code"], "#P20270105_1100")
        dot_edits = [
            e for e in self.bot.calls_of("edit_message_text")
            if e.get("message_id") == post["dot_msg_id"]
        ]
        self.assertEqual(dot_edits[-1]["text"], "#P20270105_1100")

        # تغییر زمان ← شناسه و نقطه با زمان جدید هماهنگ می‌شوند
        await self._schedule_to(post["id"], 2027, 1, 5, 14, 30)
        post = db.get_post(post["id"])
        self.assertEqual(post["code"], "#P20270105_1430")
        dot_edits = [
            e for e in self.bot.calls_of("edit_message_text")
            if e.get("message_id") == post["dot_msg_id"]
        ]
        self.assertEqual(dot_edits[-1]["text"], "#P20270105_1430")

    async def test_same_exact_minute_is_blocked(self):
        first = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            anime_name="A", created_by=5240053330,
        )
        second = db.create_post(
            test_chat_id=-100123, test_msg_id=102, text=POST_TEXT,
            anime_name="B", created_by=5240053330,
        )
        await self._schedule_to(first, 2027, 1, 5, 11, 0)
        self.assertEqual(db.get_post(first)["code"], "#P20270105_1100")

        # همان دقیقه برای پست دوم: باید رد شود و شناسهٔ تکراری ساخته نشود
        q2 = await self._schedule_to(second, 2027, 1, 5, 11, 0)
        self.assertEqual(db.get_post(second)["status"], "new")
        self.assertTrue(q2.answers and q2.answers[-1][1])
        self.assertIn("#P20270105_1100", q2.answers[-1][0])

        # ولی همان ساعت با دقیقهٔ دیگر آزاد است
        await self._schedule_to(second, 2027, 1, 5, 11, 30)
        self.assertEqual(db.get_post(second)["code"], "#P20270105_1130")

    async def test_custom_minute_flow_respects_taken_slot(self):
        from bot.services.sched import set_draft

        first = db.create_post(
            test_chat_id=-100123, test_msg_id=101, text=POST_TEXT,
            anime_name="A", created_by=5240053330,
        )
        second = db.create_post(
            test_chat_id=-100123, test_msg_id=102, text=POST_TEXT,
            anime_name="B", created_by=5240053330,
        )
        await self._schedule_to(first, 2027, 1, 5, 11, 30)

        await self._cb(f"ps:{second}")
        set_draft(self.context, second, year=2027, month=1, day=5, hour=11, minute=0)
        await self._cb(f"psu:{second}")
        self.assertEqual(self.context.user_data["flow"]["kind"], "sched_minute")

        await self._text("30")
        clash = await self._cb(f"psa:{second}")
        self.assertEqual(db.get_post(second)["status"], "new")
        self.assertTrue(clash.answers and clash.answers[-1][1])

        # دقیقهٔ آزاد را بپذیر
        await self._cb(f"ps:{second}")
        await self._cb(f"psu:{second}")
        await self._text("45")
        await self._cb(f"psa:{second}")
        self.assertEqual(db.get_post(second)["code"], "#P20270105_1145")

    async def test_manual_post_flow(self):
        query = FakeQuery("padd", FakeMessage(900, PV_CHAT))
        await dispatch_callback(make_update(chat=PV_CHAT, user=OWNER, query=query), self.context)
        self.assertEqual(self.context.user_data["flow"]["kind"], "manual_post")

        message = FakeMessage(901, PV_CHAT, text=POST_TEXT)
        await handle_text_input(make_update(message=message, chat=PV_CHAT, user=OWNER), self.context)
        posts = db.list_posts("all", 0, 5)
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0]["anime_name"], "Psycho-Pass")

    async def test_non_admin_cannot_use_callbacks(self):
        stranger = FakeUser(12345, "Stranger")
        query = FakeQuery("pl:all:0", FakeMessage(900, PV_CHAT))
        await dispatch_callback(make_update(chat=PV_CHAT, user=stranger, query=query), self.context)
        self.assertTrue(query.answers)
        self.assertTrue(query.answers[-1][1])  # alert shown
        self.assertFalse(query.edits)


if __name__ == "__main__":
    unittest.main()