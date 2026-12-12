"""The paid CV builder is off by default: its pages and APIs return 404, and
nothing a visitor sees (pages, the 404 page, emails, the PDF) links to it."""
import io
import os
import re
import sys
import unittest
from unittest.mock import patch

from pypdf import PdfReader

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import with an empty environment and no .env, so a local .env can't switch
# the builder on or load real credentials into the test process.
with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    import app as app_module  # noqa: E402

from tests.test_report_signing import CV, JOB, FakeRedis, browser_round_trip, click_confirm  # noqa: E402

app = app_module.app

BLOCKED = [
    ('GET', '/build'),
    ('GET', '/build?payment=cancelled'),
    ('POST', '/api/build/generate'),
    ('POST', '/api/build/generate-from-upload'),
    ('POST', '/api/build/create-checkout'),
    ('POST', '/api/build/create-bundle-checkout'),
    ('POST', '/api/build/webhook'),
    ('POST', '/api/build/webhook/paystack'),
    ('POST', '/api/build/free-download-nigeria'),
    ('GET', '/api/build/download/abc'),
    ('GET', '/api/build/check-payment/abc'),
    ('GET', '/static/js/builder.js'),
    ('GET', '/static/css/builder.css'),
    ('GET', '/static/js//builder.js'),
    ('GET', '/static/./js/builder.js'),
    ('GET', '/static/js/../js/builder.js'),
    ('GET', '/static/js/builder.js/'),
    ('GET', '/static/css/builder.css/.'),
    ('GET', '/static/js/builder.js%2F'),
    # The bullet and summary AI tools were only used by the builder page.
    ('POST', '/api/tools/enhance-bullet'),
    ('POST', '/api/tools/generate-summary'),
]

# A link, form or script redirect to /build or /build/..., on this site or by full URL.
BUILDER_LINK = re.compile(
    r"""(?:(?:href|action|location(?:\.href)?)\s*=\s*|(?:assign|replace|open)\(\s*)["']?"""
    r"""(?:https?://[^"'\s>]*)?/build(?:[/?#"'\s>)]|$)"""
)
# A price such as £2, £4.99 or ₦1,500. Money in a CV example ("£40K of spend",
# "a £1.2M migration") is not a price, so an amount ending in K, M or B is allowed.
PRICE = re.compile(r'[£₦]\s?\d[\d,]*(?:\.\d{1,2})?(?![\d.,]*\s?[KkMmBb]\b)')


class BuilderDisabledTest(unittest.TestCase):
    def setUp(self):
        # The switch is read on every request, so keep it unset for each test.
        env = {k: v for k, v in os.environ.items() if k != 'CV_BUILDER_ENABLED'}
        patcher = patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = app.test_client()

    def test_builder_routes_return_404(self):
        for method, path in BLOCKED:
            with self.subTest(path=path):
                r = self.client.open(path, method=method, json={})
                self.assertEqual(r.status_code, 404)

    def test_free_scan_pages_still_load(self):
        for path in ('/', '/ats-resume-checker/', '/api/health', '/sitemap.xml', '/llms.txt'):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_no_paid_builder_links(self):
        home = self.client.get('/').data.decode()
        self.assertNotIn('href="/build"', home)
        self.assertNotIn('£2', home)
        self.assertNotIn('/build<', self.client.get('/sitemap.xml').data.decode())
        llms = self.client.get('/llms.txt').data.decode()
        self.assertNotIn('£', llms)

    def assert_no_builder_upsell(self, label, text):
        with self.subTest(where=label):
            self.assertIsNone(BUILDER_LINK.search(text), f'{label} links to the builder')
            self.assertIsNone(PRICE.search(text), f'{label} shows a price')

    def test_no_builder_links_on_any_page_or_404(self):
        pages = ['/', '/privacy', '/share', '/ats-resume-checker/'] + [f'/ats-resume-checker/{slug}' for slug in app_module.ROLE_PAGES]
        for path in pages:
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assert_no_builder_upsell(path, r.data.decode())
        for path in ('/no-such-page', '/build', '/build/anything'):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 404, path)
            self.assert_no_builder_upsell(f'404 at {path}', r.data.decode())

    def test_no_builder_links_in_report_pdf_or_emails(self):
        # The real flow: scan, ask for the email, confirm, ask again, download.
        # Resend is faked, Redis is in memory and the AI call is stubbed, so
        # nothing leaves the machine.
        patches = [
            patch.dict(os.environ, {'FLASK_SECRET_KEY': 'test-only-secret', 'RESEND_API_KEY': 'test'}),
            patch.object(app_module, '_redis_client', FakeRedis()),
            patch.object(app_module.limiter, 'enabled', False),
            patch.object(app_module, 'get_ai_suggestions', return_value={'summary': 'Looks good.'}),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        sender = patch('resend.Emails.send')
        send = sender.start()
        self.addCleanup(sender.stop)

        r = self.client.post('/api/scan', data={'job_description': JOB, 'resume_text': CV})
        self.assertEqual(r.status_code, 200, r.data)
        scan = browser_round_trip(r.get_json())

        ask = {'email': 'me@example.com', 'scan_data': scan}
        self.assertEqual(self.client.post('/api/email-report', json=ask).status_code, 200)
        confirm = send.call_args[0][0]
        click_confirm(self.client, confirm)
        self.assertEqual(self.client.post('/api/email-report', json=ask).status_code, 200)
        report = send.call_args[0][0]
        self.assertIn('attachments', report)

        for label, params in (('confirm email', confirm), ('report email', report)):
            for part in ('html', 'text'):
                body = params.get(part, '')
                self.assert_no_builder_upsell(f'{label} {part}', body)
                # Emails link to nothing under /build, as a link or as plain text.
                self.assertNotIn('/build', body, f'{label} {part}')

        r = self.client.post('/api/download-report', json=scan)
        self.assertEqual(r.status_code, 200)
        pages = PdfReader(io.BytesIO(r.data)).pages
        pdf_text = ''.join(page.extract_text() for page in pages)
        self.assertIn('resumeradar.sholastechnotes.com', pdf_text)
        self.assertNotIn('/build', pdf_text)
        self.assertIsNone(PRICE.search(pdf_text))
        # Link targets too, since a link's visible text can differ from where it goes.
        uris = [str(annot.get_object().get('/A', {}).get('/URI', ''))
                for page in pages for annot in (page.get('/Annots') or [])]
        self.assertTrue(any('resumeradar.sholastechnotes.com' in uri for uri in uris), uris)
        for uri in uris:
            self.assertNotIn('/build', uri)

    def test_resend_webhook_not_blocked(self):
        r = self.client.post('/api/build/webhook/resend', data=b'{}')
        self.assertNotEqual(r.status_code, 404)


if __name__ == '__main__':
    unittest.main()
