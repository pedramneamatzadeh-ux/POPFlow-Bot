"""تست تمیزکاری مارکداون خام پست."""

import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bot.services.fields import build_formatted_text  # noqa: E402
from bot.services.md_clean import strip_markdown  # noqa: E402


class StripMarkdownTests(unittest.TestCase):
    def test_no_markers_is_untouched(self):
        text = "🍀 سال انتشار: 2026 Spring\n🧧 خلاصه داستان ( کلیک کنید )"
        clean, entities = strip_markdown(text)
        self.assertEqual(clean, text)
        self.assertEqual(entities, [])

    def test_bold_markers_become_entity(self):
        text = "**🍀 سال انتشار: 2024 Spring**"
        clean, entities = strip_markdown(text)
        self.assertEqual(clean, "🍀 سال انتشار: 2024 Spring")
        self.assertEqual(len(entities), 1)
        self.assertEqual(entities[0]["type"], "bold")
        self.assertEqual(entities[0]["offset"], 0)
        self.assertEqual(entities[0]["length"], len(clean))

    def test_bold_does_not_span_lines(self):
        text = "خط اول **بی‌مثال\nخط دوم"
        clean, entities = strip_markdown(text)
        self.assertEqual(clean, text)
        self.assertEqual(entities, [])

    def test_link_becomes_text_link(self):
        text = "🧧 خلاصه داستان ( [کلیک کنید](https://t.me/x/1) )"
        clean, entities = strip_markdown(text)
        self.assertNotIn("](", clean)
        link = [e for e in entities if e["type"] == "text_link"][0]
        self.assertEqual(link["url"], "https://t.me/x/1")
        self.assertEqual(clean[link["offset"]:link["offset"] + link["length"]], "کلیک کنید")

    def test_quote_lines_become_blockquote(self):
        text = "> 🧧 خلاصه داستان\n> 🌸 @POPAnimes\nمتن عادی"
        clean, entities = strip_markdown(text)
        self.assertTrue(clean.startswith("🧧 خلاصه داستان"))
        quotes = [e for e in entities if e["type"] == "blockquote"]
        self.assertEqual(len(quotes), 1)
        self.assertEqual(
            clean[quotes[0]["offset"]:quotes[0]["offset"] + quotes[0]["length"]],
            "🧧 خلاصه داستان\n🌸 @POPAnimes",
        )


class BuildFormattedTextTests(unittest.TestCase):
    def test_raw_markdown_year_line_is_formatted_correctly(self):
        text = "**🍀 سال انتشار: 2024 Spring**\n🤝 استودیو سازنده: Studio X"
        clean, entities = build_formatted_text(text, [])
        self.assertNotIn("**", clean)
        bold = [
            clean[e["offset"]:e["offset"] + e["length"]]
            for e in entities
            if e["type"] == "bold"
        ]
        self.assertEqual(bold, ["2024 Spring"])

    def test_idempotent_after_cleaning(self):
        text = "**🍀 سال انتشار: 2024 Spring**"
        clean, entities = build_formatted_text(text, [])
        clean2, entities2 = build_formatted_text(clean, entities)
        self.assertEqual(clean, clean2)
        self.assertEqual(
            {(e["type"], e["offset"], e["length"]) for e in entities},
            {(e["type"], e["offset"], e["length"]) for e in entities2},
        )


if __name__ == "__main__":
    unittest.main()