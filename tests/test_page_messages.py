"""A page may only say "copied" when the text was copied (#123).

One helper per page touches the clipboard and answers true or false. This
fails for a copy button that goes round it. The user check
(tests/user-check/messages.spec.ts) presses every copy button with copying
allowed, refused and missing.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLIPBOARD = re.compile(r"navigator\s*\.\s*clipboard|execCommand")
# builder.js belongs to the switched-off CV builder.
SCRIPTS = [p for p in sorted((ROOT / "static/js").glob("*.js")) if p.name != "builder.js"]
PAGES = [p for p in sorted((ROOT / "templates").glob("*.html")) if p.name != "build.html"]


def without_copy_helper(source):
    """The source with the body of copyText() taken out."""
    start = re.search(r"(?:async |function )copyText\(\w+\) \{", source)
    if not start:
        return source
    depth, end = 1, start.end()
    while depth:
        depth += {"{": 1, "}": -1}.get(source[end], 0)
        end += 1
    return source[:start.start()] + source[end:]


class PageMessageTests(unittest.TestCase):
    def test_only_the_copy_helper_touches_the_clipboard(self):
        self.assertTrue(SCRIPTS and PAGES)
        for path in SCRIPTS + PAGES:
            left = without_copy_helper(path.read_text(encoding="utf-8"))
            self.assertIsNone(CLIPBOARD.search(left), f"{path.name} copies without copyText()")

    def test_every_copy_uses_the_answer(self):
        """`copyText(x);` on its own can't know whether it worked."""
        for path in SCRIPTS:
            source = path.read_text(encoding="utf-8")
            for call in re.finditer(r"copyText\(", without_copy_helper(source)):
                line = without_copy_helper(source)[:call.start()].rsplit("\n", 1)[-1]
                rest = without_copy_helper(source)[call.start():call.start() + 200]
                used = re.search(r"(if \(|= |, \()\s*\(?await [\w.]*$", line) or ".then(" in rest.split(";")[0]
                self.assertTrue(used, f"{path.name}: {line.strip()}copyText(...) ignores the answer")


if __name__ == "__main__":
    unittest.main()
