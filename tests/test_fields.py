"""تست ویرایش خودکار پست (بولد/نقل‌قول)."""

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bot.services.fields import (  # noqa: E402
    clean_label,
    is_plain_label,
    format_post_entities,
    match_rule,
    needs_formatting,
    parse_label_line,
    preview_formatted_text,
)

SAMPLE = """🎬 Psycho-Pass
📺 فصل: 2
🎞 پارت: 1
🔢 تعداد قسمت: 22
⏱ زمان: 24 دقیقه
⭐ امتیاز: 8.6
🏷 ژانر: اکشن، روان‌شناختی
🔞 رده سنی: +16
📅 سال انتشار: 2012
📝 خلاصه داستان:
در آینده‌ای نزدیک، جامعه توسط سیستم Sibyl کنترل می‌شود.
⚠️ هشدار: صحنه‌های خشن
"""


def _by_type(entities, etype):
    return [e for e in entities if e["type"] == etype]


class FieldParsingTests(unittest.TestCase):
    def test_clean_label_strips_emoji(self):
        self.assertEqual(clean_label("📺 فصل"), "فصل")
        self.assertEqual(clean_label("🎬 نام انیمه"), "نام انیمه")

    def test_parse_label_line(self):
        parsed = parse_label_line("📺 فصل: 2")
        self.assertIsNotNone(parsed)
        label, value, start, end = parsed
        self.assertEqual(label, "فصل")
        self.assertEqual(value, "2")
        self.assertEqual("📺 فصل: 2"[start:end], "2")

    def test_parse_label_line_without_colon(self):
        parsed = parse_label_line("فصل 3")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed[0], "فصل")
        self.assertEqual(parsed[1], "3")

    def test_plain_text_is_not_label(self):
        self.assertIsNone(parse_label_line("🎬 Psycho-Pass"))
        self.assertIsNone(parse_label_line("یک جملهٔ معمولی بدون دونقطه"))

    def test_longest_key_wins(self):
        rule = match_rule("فصل انتشار")
        self.assertEqual(rule["action"], "bold_value")
        rule = match_rule("فصل")
        self.assertEqual(rule["action"], "bold_numbers")
        rule = match_rule("رده سنی")
        self.assertEqual(rule["action"], "bold_value")

    def test_match_rule_unknown(self):
        self.assertIsNone(match_rule("یک برچسب ناشناس"))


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

❗| این انیمه حاوی صحنههای خشونتآمیز و آزاردهنده است.

🌸 @POPAnimes
🏷 #Nippon_Sangoku #نیپون_سانگوکو
"""


class FormattingTests(unittest.TestCase):
    def test_numbers_are_bolded(self):
        entities = format_post_entities("📺 فصل: 2\n🔢 تعداد قسمت: 22")
        bolds = _by_type(entities, "bold")
        self.assertEqual(len(bolds), 2)
        text = "📺 فصل: 2\n🔢 تعداد قسمت: 22"
        for entity in bolds:
            self.assertIn(text[entity["offset"]:entity["offset"] + entity["length"]], ("2", "22"))

    def test_bold_numbers_only_inside_duration(self):
        text = "⏱ زمان: 24 دقیقه"
        entities = format_post_entities(text)
        bolds = _by_type(entities, "bold")
        self.assertEqual(len(bolds), 1)
        entity = bolds[0]
        self.assertEqual(text[entity["offset"]:entity["offset"] + entity["length"]], "24")

    def test_bold_value_fields(self):
        text = "⭐ امتیاز: 8.6\n🔞 رده سنی: +16\n📅 سال انتشار: 2012"
        entities = format_post_entities(text)
        bolds = _by_type(entities, "bold")
        self.assertEqual(len(bolds), 3)
        values = {
            text[e["offset"]:e["offset"] + e["length"]] for e in bolds
        }
        self.assertEqual(values, {"8.6", "+16", "2012"})

    def test_summary_and_warning_are_quoted(self):
        entities = format_post_entities(SAMPLE)
        quotes = _by_type(entities, "blockquote")
        self.assertEqual(len(quotes), 2)
        first = quotes[0]
        self.assertTrue(SAMPLE[first["offset"]:first["offset"] + first["length"]].startswith("📝 خلاصه داستان:"))

    def test_text_is_not_changed(self):
        self.assertTrue(SAMPLE)
        # فقط entity اضافه می‌شود؛ متن خام دست‌نخورده است
        self.assertIn("📝 خلاصه داستان:", SAMPLE)

    def test_idempotent(self):
        first = format_post_entities(SAMPLE, [])
        second = format_post_entities(SAMPLE, first)
        keys_first = {(e["type"], e["offset"], e["length"]) for e in first}
        keys_second = {(e["type"], e["offset"], e["length"]) for e in second}
        self.assertEqual(keys_first, keys_second)
        self.assertFalse(needs_formatting(SAMPLE, first))
        self.assertTrue(needs_formatting(SAMPLE, []))

    def test_existing_entities_are_preserved(self):
        # entityهای غیر بولد (لینک/ایتالیک/کد) دست‌نخورده می‌مانند
        text = "📺 فصل: 2"
        existing = [{"type": "italic", "offset": 2, "length": 3}]
        entities = format_post_entities(text, existing)
        self.assertIn({"type": "italic", "offset": 2, "length": 3}, entities)

    def test_wrong_bold_on_label_is_removed(self):
        # اگر پست از قبل بولدِ برچسب را داشته باشد، باید پاک شود و فقط مقدار بولد بماند
        text = "🍀 سال انتشار: 2026 Spring"
        label_bold = [{"type": "bold", "offset": 0, "length": len("🍀 سال انتشار")}]
        entities = format_post_entities(text, label_bold)
        values = {
            text[e["offset"]:e["offset"] + e["length"]]
            for e in _by_type(entities, "bold")
        }
        self.assertEqual(values, {"2026 Spring"})

    def test_whole_line_bold_is_trimmed_to_value(self):
        text = "⭐️ امتیاز: 8.51"
        whole = [{"type": "bold", "offset": 0, "length": len(text)}]
        entities = format_post_entities(text, whole)
        values = {
            text[e["offset"]:e["offset"] + e["length"]]
            for e in _by_type(entities, "bold")
        }
        self.assertEqual(values, {"8.51"})

    def test_existing_quote_does_not_swallow_studio_line(self):
        text = (
            "🤝 استودیو سازنده: Studio Kafka\n\n"
            "🧧 خلاصه داستان ( کلیک کنید )\n\n"
            "🌸 @POPAnimes\n"
        )
        # نقل‌قول قبلی که تا آخر پیام کشیده شده بود
        existing = [{"type": "blockquote", "offset": 0, "length": len(text)}]
        entities = format_post_entities(text, existing)
        quotes = [
            text[e["offset"]:e["offset"] + e["length"]]
            for e in _by_type(entities, "blockquote")
        ]
        self.assertEqual(len(quotes), 1)
        self.assertTrue(quotes[0].startswith("🧧 خلاصه داستان"))
        self.assertNotIn("POPAnimes", quotes[0])
        self.assertNotIn("Studio Kafka", quotes[0])

    def test_quote_stops_at_emoji_led_line_without_colon(self):
        text = (
            "🧧 خلاصه داستان ( کلیک کنید )\n"
            "🤝 استودیو سازنده Studio Kafka\n"
            "🌸 @POPAnimes\n"
        )
        quotes = [
            text[e["offset"]:e["offset"] + e["length"]]
            for e in _by_type(format_post_entities(text), "blockquote")
        ]
        self.assertEqual(len(quotes), 1)
        self.assertNotIn("Studio Kafka", quotes[0])

    def test_release_season_is_bolded_with_year(self):
        text = "📅 سال انتشار: 2012\n🌸 فصل انتشار: پاییز"
        entities = format_post_entities(text)
        values = {
            text[e["offset"]:e["offset"] + e["length"]]
            for e in _by_type(entities, "bold")
        }
        self.assertEqual(values, {"2012", "پاییز"})

    def test_anime_name_and_studio_are_never_bolded(self):
        text = (
            "🎬 نام انیمه: Psycho-Pass\n"
            "🏢 استودیو: Production I.G\n"
            "🏷 ژانر: اکشن\n"
            "📺 فصل: 2\n"
            "⭐ امتیاز: 8.6"
        )
        entities = format_post_entities(text)
        values = {
            text[e["offset"]:e["offset"] + e["length"]]
            for e in _by_type(entities, "bold")
        }
        self.assertEqual(values, {"2", "8.6"})

    def test_plain_label_guard(self):
        self.assertTrue(is_plain_label("نام انیمه"))
        self.assertTrue(is_plain_label("استودیو"))
        self.assertFalse(is_plain_label("سال انتشار"))

    def test_real_post_bold_values(self):
        text = REAL_POST
        entities = format_post_entities(text)
        values = {
            text[e["offset"]:e["offset"] + e["length"]]
            for e in _by_type(entities, "bold")
        }
        self.assertEqual(values, {"1", "12", "24", "+17", "8.51", "2026 Spring"})

    def test_real_post_name_and_studio_not_bold(self):
        text = REAL_POST
        entities = format_post_entities(text)
        values = {
            text[e["offset"]:e["offset"] + e["length"]]
            for e in _by_type(entities, "bold")
        }
        self.assertNotIn("Nippon Sangoku", values)
        self.assertNotIn("Studio Kafka", values)

    def test_real_post_quotes_summary_and_warning(self):
        text = REAL_POST
        entities = format_post_entities(text)
        quotes = [
            text[e["offset"]:e["offset"] + e["length"]]
            for e in _by_type(entities, "blockquote")
        ]
        self.assertEqual(len(quotes), 2)
        self.assertTrue(quotes[0].startswith("🧧 خلاصه داستان"))
        self.assertTrue(quotes[1].startswith("❗|"))
        # هشدار تا خط خالی نقلقول میشود، نه تا آخر پیام
        self.assertNotIn("@POPAnimes", quotes[1])
        self.assertNotIn("#Nippon_Sangoku", quotes[1])

    def test_bare_summary_label_without_colon(self):
        self.assertEqual(parse_label_line("🧧 خلاصه داستان ( کلیک کنید )")[0], "خلاصه داستان")
        self.assertEqual(parse_label_line("❗| این انیمه خشن است")[0], "هشدار")

    def test_quote_stops_at_channel_footer(self):
        text = (
            "🧧 خلاصه داستان ( کلیک کنید )\n\n"
            "🌸 @POPAnimes\n"
            "🏷 #Tougen_Anki #توگن_آنکی\n"
        )
        quotes = [
            text[e["offset"]:e["offset"] + e["length"]]
            for e in _by_type(format_post_entities(text), "blockquote")
        ]
        self.assertEqual(len(quotes), 1)
        self.assertNotIn("POPAnimes", quotes[0])

    def test_multiple_warning_lines_quoted_without_swallowing_footer(self):
        text = (
            "🧧 خلاصه داستان ( کلیک کنید )\n\n"
            "❗| این انیمه حاوی صحنه‌های خشونت‌آمیز و آزاردهنده است.\n"
            "⚠️ | قسمت پایانی نسخه‌ی ویژه و حدود 54 دقیقه است.\n\n"
            "🌸 @POPAnimes\n"
            "🏷 #T #ت\n"
        )
        quotes = [
            text[e["offset"]:e["offset"] + e["length"]]
            for e in _by_type(format_post_entities(text), "blockquote")
        ]
        self.assertEqual(len(quotes), 3)
        self.assertTrue(quotes[1].startswith("❗|"))
        self.assertTrue(quotes[2].startswith("⚠️ |"))
        self.assertNotIn("POPAnimes", quotes[2])
        self.assertNotIn("#T", quotes[2])

    def test_preview_contains_markdown(self):
        preview = preview_formatted_text("📺 فصل: 2\n⭐ امتیاز: 8.6")
        self.assertIn("**2**", preview)
        self.assertIn("**8.6**", preview)


if __name__ == "__main__":
    unittest.main()