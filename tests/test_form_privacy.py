"""Form text must never reach a web address, whatever stops the page's script (#139)."""
import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("REDIS_URL", "")

import app as app_module  # noqa: E402

FORM = re.compile(r"<form\b([^>]*)>(.*?)</form>", re.DOTALL)
FIELD = re.compile(r"<(?:textarea|input|select)\b[^>]*>")
NOT_SENT = "Nothing you typed was sent."


class FormPrivacyTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()

    def test_every_form_that_sends_a_field_uses_post(self):
        """The browser submits a form itself when no script handles it. A GET
        form puts every named field in the address."""
        forms = 0
        for path in sorted((ROOT / "templates").glob("*.html")):
            for attrs, body in FORM.findall(path.read_text(encoding="utf-8")):
                forms += 1
                named = [f for f in FIELD.findall(body) if re.search(r"\sname=", f)]
                if named:
                    self.assertRegex(attrs, r'method="post"', f"{path.name}: {named}")
        self.assertGreaterEqual(forms, 6)

    def test_cv_and_job_boxes_are_never_sent_by_the_browser_itself(self):
        """No name means the browser leaves the box out of any submit."""
        for template in ("index.html", "clinic.html"):
            html = (ROOT / "templates" / template).read_text(encoding="utf-8")
            attrs = re.search(r'<form\b([^>]*id="scanForm"[^>]*)>', html).group(1)
            self.assertIn('method="post"', attrs, template)
            for field in ("resumeText", "jobDescription", "resumeFile"):
                tag = next(f for f in FIELD.findall(html) if f'id="{field}"' in f)
                self.assertNotRegex(tag, r"\sname=", f"{template} #{field}")

    def test_a_submit_the_script_missed_gets_an_explanation(self):
        self.assertNotIn(NOT_SENT, self.client.get("/").get_data(as_text=True))
        page = self.client.post("/", data={"job_description": "PRIVATE-MARKER"})
        self.assertEqual(page.status_code, 200)
        self.assertIn(NOT_SENT, page.get_data(as_text=True))
        self.assertNotIn("PRIVATE-MARKER", page.get_data(as_text=True))

    def test_the_closed_clinic_stays_hidden_from_a_post(self):
        with patch.dict(os.environ, {"CLINIC_ACCESS_CODE": ""}):
            self.assertEqual(self.client.post("/clinic").status_code, 404)


if __name__ == "__main__":
    unittest.main()
