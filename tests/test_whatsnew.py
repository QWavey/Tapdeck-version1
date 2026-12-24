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
                             ["Big thing", "Older change", "Fixed: the terminal lost lines"], "new things first")
            self.assertEqual(whatsnew.notes_since("1.3.0", "1.3.0", p), [])
            self.assertEqual(whatsnew.notes_since("1.0", "1.3.0", os.path.join(d, "missing.md")), [])

    def test_what_it_is_about_and_for_whom(self):
        s = whatsnew.short
        self.assertEqual(s("- Fixed: terminal: lines with tabs keep their end when the text gets bigger, and the prompt stays"),
                         "Fixed: terminal: lines with tabs keep their end when the text gets bigger")
        self.assertIn("log out and in once", s("- Fixed: the slider moved, but nothing happened, when it was too old. It dims itself now: log out and in once after this."))
        text = "## 2.0.0\n- Fixed: a\n- Added: phones: b\n- Improved: c: log out and in once\n- Fixed: PCs: d\n- Added: e\n"
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "C.md")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(text)
            got = [whatsnew.notes_since("1.0", "2.0.0", p, phone=x) for x in (False, True)]
        self.assertEqual([[x.split(" (")[0][-1] if "log out" not in x else "c" for x in g] for g in got], [["c", "e", "a", "d"], ["c", "e", "b", "a"]][:1] + [["c", "b", "e", "a"]])

    def test_real_changelog_has_current_version(self):
        from tapdeck import __version__
        self.assertTrue(whatsnew.notes_since("0.0.1", __version__), "CHANGELOG.md needs a section for this version")


if __name__ == "__main__":
    unittest.main()
