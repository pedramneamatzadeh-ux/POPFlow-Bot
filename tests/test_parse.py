"""تست استخراج متادیتا و تشخیص پست."""

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bot.services.post_parse import (  # noqa: E402
    extract_metadata,
    has_any_metadata,
    looks_like_post,
)

POST = """🎬 Psycho-Pass
📺 فصل: 2
🎞 پارت: 1
🔢 تعداد قسمت: 22
⏱ زمان: 24 دقیقه
⭐ امتیاز: ۸.۶
🏷 ژانر: اکشن، روان‌شناختی
🔞 رده سنی: +16
📅 سال انتشار: 2012
🌸 فصل انتشار: پاییز ۲۰۱۲
🏢 استودیو: Production I.G
📝 خلاصه داستان:
در آینده‌ای نزدیک جامعه توسط سیستم Sibyl کنترل می‌شود.
⚠️ هشدار: صحنه‌های خشن
"""


REAL_POST = """⛩ Anime: Nippon Sangoku

📌 نام انگلیسی: Nippon Sangoku: The Three Nations of the Crimson Sun
📌 نام فارسی: نیپون سانگوکو: سه سرزمین خورشید سرخ
――――――――――――
🏵 فصل: 1
✨ تعداد قسمت: 12
🕯 وضعیت: پایان یافته
🎭 ژانر: #درام #نظامی

🟩 اطلاعات تکمیلی 🟩
――――――――――――
⏱️ زمان: هر قسمت 24 دقیقه
👥 رده سنی: +17
📍 ساخت: ژاپن
💬 زبان: ژاپنی
⭐️ امتیاز: 8.51
🍀 سال انتشار: 2026 Spring
🤝 استودیو سازنده: Studio Kafka

🧧 خلاصه داستان ( کلیک کنید )

❗| این انیمه حاوی صحنه‌های خشونت‌آمیز و آزاردهنده است.

🌸 @POPAnimes
🏷 #Nippon_Sangoku #نیپون_سانگوکو
"""


class MetadataTests(unittest.TestCase):
    def test_extract_all_fields(self):
        meta = extract_metadata(POST)
        self.assertEqual(meta["anime_name"], "Psycho-Pass")
        self.assertEqual(meta["season"], "2")
        self.assertEqual(meta["part"], "1")
        self.assertEqual(meta["episodes"], "22")
        self.assertEqual(meta["score"], "8.6")
        self.assertEqual(meta["genres"], "اکشن، روان‌شناختی")
        self.assertEqual(meta["age_rating"], "+16")
        self.assertEqual(meta["release_year"], "2012")
        self.assertEqual(meta["release_season"], "پاییز ۲۰۱۲")
        self.assertEqual(meta["studio"], "Production I.G")
        self.assertIn("Sibyl", meta["summary"])

    def test_missing_fields_are_empty(self):
        meta = extract_metadata("🎬 Solo Leveling\n📝 خلاصه داستان: ...")
        self.assertEqual(meta["anime_name"], "Solo Leveling")
        self.assertEqual(meta["season"], "")
        self.assertEqual(meta["score"], "")

    def test_title_only_text_is_not_a_post(self):
        # متنی که هیچ برچسب پست ندارد، پست محسوب نمی‌شود
        meta = extract_metadata("🎬 Solo Leveling")
        self.assertEqual(meta["anime_name"], "")
        self.assertFalse(has_any_metadata(meta))

    def test_empty_marker(self):
        meta = extract_metadata("🎬 Movie\n📺 فصل: ندارد\n🎞 پارت: -")
        self.assertEqual(meta["season"], "")
        self.assertEqual(meta["part"], "")

    def test_episode_range(self):
        meta = extract_metadata("🎬 Anime\n🔢 تعداد قسمت: 1-24")
        self.assertEqual(meta["episodes"], "1-24")

    def test_persian_digits(self):
        meta = extract_metadata("🎬 Anime\n📺 فصل: ۲\n⭐ امتیاز: ۹/۱۰")
        self.assertEqual(meta["season"], "2")
        self.assertEqual(meta["score"], "9/10")

    def test_real_post_metadata(self):
        meta = extract_metadata(REAL_POST)
        self.assertEqual(meta["anime_name"], "Nippon Sangoku")
        self.assertEqual(meta["season"], "1")
        self.assertEqual(meta["episodes"], "12")
        self.assertEqual(meta["score"], "8.51")
        self.assertEqual(meta["age_rating"], "+17")
        self.assertEqual(meta["genres"], "درام، نظامی")
        self.assertEqual(meta["release_year"], "2026")
        self.assertEqual(meta["release_season"], "بهار")
        self.assertEqual(meta["studio"], "Studio Kafka")
        # خلاصه لینک است؛ «( کلیک کنید )» نباید ذخیره شود
        self.assertEqual(meta["summary"], "")

    def test_genres_hashtags(self):
        meta = extract_metadata("🎭 ژانر: #درام #نظامی\n📺 فصل: 1")
        self.assertEqual(meta["genres"], "درام، نظامی")
        meta = extract_metadata("🎭 ژانر: اکشن، روان‌شناختی\n📺 فصل: 1")
        self.assertEqual(meta["genres"], "اکشن، روان‌شناختی")

    def test_release_year_with_english_season(self):
        meta = extract_metadata("🍀 سال انتشار: 2026 Spring\n📺 فصل: 1")
        self.assertEqual(meta["release_year"], "2026")
        self.assertEqual(meta["release_season"], "بهار")
        meta = extract_metadata("🍀 سال انتشار: 2024 Fall\n📺 فصل: 1")
        self.assertEqual(meta["release_season"], "پاییز")
        meta = extract_metadata("🍀 سال انتشار: 2024\n📺 فصل: 1")
        self.assertEqual(meta["release_season"], "")

    def test_anime_line_wins_over_english_name(self):
        meta = extract_metadata(
            "⛩ Anime: Short Name\n📌 نام انگلیسی: Long English Name\n📺 فصل: 1"
        )
        self.assertEqual(meta["anime_name"], "Short Name")

    def test_part_from_season_line(self):
        meta = extract_metadata("🏵 فصل: 1 - پارت 2\n✨ تعداد قسمت: 13 + OVA")
        self.assertEqual(meta["season"], "1")
        self.assertEqual(meta["part"], "2")
        self.assertEqual(meta["episodes"], "13")

    def test_movie_season_line(self):
        meta = extract_metadata("🏵 فصل: - سینمایی\n✨ تعداد قسمت: 1")
        self.assertEqual(meta["season"], "سینمایی")
        self.assertEqual(meta["episodes"], "1")

    def test_summary_does_not_swallow_channel_footer(self):
        text = (
            "🧧 خلاصه داستان ( کلیک کنید )\n\n"
            "🌸 @POPAnimes\n"
            "🏷 #T #ت\n"
        )
        meta = extract_metadata(text)
        self.assertEqual(meta["summary"], "")

    def test_has_any_metadata(self):
        self.assertTrue(has_any_metadata(extract_metadata(POST)))
        self.assertFalse(has_any_metadata(extract_metadata("سلام")))


class DetectPostTests(unittest.TestCase):
    def test_post_detected(self):
        self.assertTrue(looks_like_post(POST))
        self.assertTrue(looks_like_post("📺 فصل: 1\n📝 خلاصه داستان: ..."))

    def test_non_post_ignored(self):
        self.assertFalse(looks_like_post("سلام، فردا ساعت ۸ پست می‌گذارم"))
        self.assertFalse(looks_like_post(""))
        self.assertFalse(looks_like_post("🎬 Psycho-Pass"))
        self.assertFalse(looks_like_post("https://t.me/channel/123"))


if __name__ == "__main__":
    unittest.main()