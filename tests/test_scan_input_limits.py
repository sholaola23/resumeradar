"""/api/scan and the cover letter reject oversized text before doing any work."""
import io
import os
import unittest
from unittest.mock import patch

from docx import Document

with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    import app as product

JD = "We need Python AWS Docker Kubernetes experience, required for this role. " * 10
CV = "Built Python services on AWS with Docker and Kubernetes for five years. " * 10


def _docx_bytes(text):
    doc = Document()
    for i in range(0, len(text), 2000):
        doc.add_paragraph(text[i:i + 2000])
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


class ScanInputLimitTests(unittest.TestCase):
    def setUp(self):
        product.app.config['TESTING'] = True
        product.limiter.enabled = False
        self.client = product.app.test_client()

    def tearDown(self):
        product.limiter.enabled = True

    def _scan(self, data, **kw):
        return self.client.post('/api/scan', data=data, **kw)

    def test_oversized_job_description_rejected_fast(self):
        big = "Python AWS Docker required. " * 20_000  # ~560k chars
        with patch.object(product, 'extract_keywords_from_text') as kw:
            resp = self._scan({'job_description': big, 'resume_text': CV})
            kw.assert_not_called()
        self.assertEqual(resp.status_code, 400)
        self.assertIn('job description is too long', resp.get_json()['error'])

    def test_oversized_pasted_cv_rejected(self):
        big = "Python " * (product.MAX_RESUME_CHARS // 7 + 10)
        with patch.object(product, 'extract_keywords_from_text') as kw:
            resp = self._scan({'job_description': JD, 'resume_text': big})
            kw.assert_not_called()
        self.assertEqual(resp.status_code, 400)
        self.assertIn('CV text is too long', resp.get_json()['error'])

    def test_oversized_uploaded_cv_rejected_and_file_removed(self):
        text = "Python AWS Docker Kubernetes delivery. " * 2000  # ~78k chars
        before = set(os.listdir(product.UPLOAD_FOLDER))
        with patch.object(product, 'extract_keywords_from_text') as kw:
            resp = self._scan(
                {'job_description': JD,
                 'resume_file': (io.BytesIO(_docx_bytes(text)), 'cv.docx')},
                content_type='multipart/form-data')
            kw.assert_not_called()
        self.assertEqual(resp.status_code, 400)
        self.assertIn('more text than a CV', resp.get_json()['error'])
        self.assertEqual(set(os.listdir(product.UPLOAD_FOLDER)), before)

    def test_inputs_at_the_limit_still_scan(self):
        jd = (JD * 100)[:product.MAX_JOB_DESCRIPTION_CHARS]
        cv = (CV * 200)[:product.MAX_RESUME_CHARS]
        with patch.object(product, 'get_ai_suggestions', return_value={}):
            resp = self._scan({'job_description': jd, 'resume_text': cv})
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True)[:300])
        self.assertTrue(resp.get_json()['success'])


class CoverLetterInputLimitTests(unittest.TestCase):
    """The cover letter takes the same text sizes as the scan, no more."""

    def setUp(self):
        product.limiter.enabled = False
        self.addCleanup(setattr, product.limiter, 'enabled', True)
        self.client = product.app.test_client()

    def _post(self, resume_text, job_description):
        """Post with the letter writer and both allowances patched, and return
        the response and the three mocks."""
        with patch.object(product, 'generate_cover_letter', return_value={'cover_letter': 'ok'}) as write, \
                patch.object(product.ai_ratelimit, 'check_and_increment', return_value='use') as daily, \
                patch.object(product.bundle_credits, 'use_credit', return_value={'ok': False}) as credit:
            resp = self.client.post('/api/generate/cover-letter', json={
                'resume_text': resume_text, 'job_description': job_description, 'bundle_token': 'token'})
        return resp, write, daily, credit

    def _assert_refused(self, result, message):
        resp, *mocks = result
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()['error'], message)
        for mock in mocks:
            mock.assert_not_called()

    def test_one_character_over_the_job_limit_is_refused(self):
        jd = (JD * 100)[:product.MAX_JOB_DESCRIPTION_CHARS].strip().ljust(product.MAX_JOB_DESCRIPTION_CHARS + 1, 'x')
        self._assert_refused(self._post(CV, jd), product.JOB_DESCRIPTION_TOO_LONG_MESSAGE)

    def test_one_character_over_the_cv_limit_is_refused(self):
        cv = (CV * 200)[:product.MAX_RESUME_CHARS].strip().ljust(product.MAX_RESUME_CHARS + 1, 'x')
        self._assert_refused(self._post(cv, JD), product.RESUME_TEXT_TOO_LONG_MESSAGE)

    def test_text_at_both_limits_still_gets_a_letter(self):
        jd = (JD * 100)[:product.MAX_JOB_DESCRIPTION_CHARS].strip().ljust(product.MAX_JOB_DESCRIPTION_CHARS, 'x')
        cv = (CV * 200)[:product.MAX_RESUME_CHARS].strip().ljust(product.MAX_RESUME_CHARS, 'x')
        resp, write, _, _ = self._post(cv, jd)
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True)[:300])
        write.assert_called_once_with(cv, jd)


if __name__ == '__main__':
    unittest.main()
