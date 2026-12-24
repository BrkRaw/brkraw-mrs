"""Tests for release_notes_section.py (unittest only: the CI runs no pytest)."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import release_notes_section as rns  # noqa: E402

REPOSITORY = "BrkRaw/brkraw-mrs"
NOTES = """# Release v1.1.0

New.

```bash
# a comment, no heading
# Release v0.0.1
```

~~~~
~~~
# Release v0.0.2
~~~~

# A plain heading stays.

# Release v1.0.0

Old.

# Release v0.9.0

"""


def link(tag):
    return ("All versions: [RELEASE_NOTES.md]"
            f"(https://github.com/{REPOSITORY}/blob/{tag}/RELEASE_NOTES.md)")


class ExtractSectionTest(unittest.TestCase):
    def test_section_ends_before_the_next_release_heading(self):
        section = rns.extract_section(NOTES, "1.1.0")
        self.assertEqual(section.splitlines()[0], "# Release v1.1.0")
        self.assertTrue(section.endswith("# A plain heading stays."))
        self.assertNotIn("Old.", section)

    def test_older_section(self):
        self.assertEqual(rns.extract_section(NOTES, "1.0.0"), "# Release v1.0.0\n\nOld.")

    def test_heading_inside_a_code_fence_is_no_heading(self):
        section = rns.extract_section(NOTES, "1.1.0")
        self.assertIn("# Release v0.0.1", section)
        self.assertIn("# Release v0.0.2", section)
        for tag in ("0.0.1", "0.0.2"):
            with self.assertRaises(rns.SectionError):
                rns.extract_section(NOTES, tag)

    def test_link_to_the_full_notes_at_the_tag(self):
        body = rns.release_body(NOTES, "1.0.0", REPOSITORY)
        self.assertEqual(body.splitlines()[-1], link("1.0.0"))


class MainTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        # Without the variable the script uses its default repository name.
        os.environ.pop("GITHUB_REPOSITORY", None)

    def run_main(self, *args):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = rns.main(list(args))
        return code, err.getvalue()

    def test_missing_or_empty_section_fails_and_writes_no_file(self):
        notes = self.tmp / "notes.md"
        notes.write_text(NOTES, encoding="utf-8")
        out = self.tmp / "out.md"
        for tag in ("9.9.9", "1.1", "v1.0.0", "0.9.0"):
            with self.subTest(tag=tag):
                code, err = self.run_main(
                    "--tag", tag, "--file", str(notes), "--output", str(out))
                self.assertEqual(code, 1)
                self.assertIn(tag, err)
                self.assertFalse(out.exists())

    def test_missing_notes_file_fails_and_writes_no_file(self):
        out = self.tmp / "out.md"
        code, _ = self.run_main(
            "--tag", "1.0.0", "--file", str(self.tmp / "none.md"), "--output", str(out))
        self.assertEqual(code, 1)
        self.assertFalse(out.exists())

    def test_writes_one_section_and_the_link(self):
        notes = self.tmp / "notes.md"
        notes.write_text(NOTES, encoding="utf-8")
        out = self.tmp / "out.md"
        code, err = self.run_main(
            "--tag", "1.0.0", "--file", str(notes), "--output", str(out))
        self.assertEqual(code, 0, err)
        lines = out.read_text(encoding="utf-8").splitlines()
        headings = [line for line in lines if line.startswith("# Release v")]
        self.assertEqual(headings, ["# Release v1.0.0"])
        self.assertEqual(lines[-1], link("1.0.0"))


if __name__ == "__main__":
    unittest.main()
