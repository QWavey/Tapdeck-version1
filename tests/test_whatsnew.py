"""'What's new' lines from the changelog."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tapdeck import whatsnew  # noqa: E402


class WhatsNewTests(unittest.TestCase):
    def test_short_lines_and_range(self):
        text = ("# Changelog\n\n## 1.3.0\n- **Big thing**: long explanation here.\n- Fixed: the terminal lost lines (details) when it was resized\n\n"
                "## 1.2.0\n- Older change\n\n## 1.1.0\n- Too old\n")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "CHANGELOG.md")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(text)
            self.assertEqual(whatsnew.notes_since("1.1.0", "1.3.0", p),
                             ["Big thing", "Fixed: the terminal lost lines", "Older change"])
            self.assertEqual(whatsnew.notes_since("1.3.0", "1.3.0", p), [])
            self.assertEqual(whatsnew.notes_since("1.0", "1.3.0", os.path.join(d, "missing.md")), [])

    def test_real_changelog_has_current_version(self):
        from tapdeck import __version__
        self.assertTrue(whatsnew.notes_since("0.0.1", __version__), "CHANGELOG.md needs a section for this version")


if __name__ == "__main__":
    unittest.main()
