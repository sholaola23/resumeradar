"""Clinic mode (backend/clinic.py and the /clinic routes in app.py).

Runs the real routes against a private redis-server on a Unix socket, with
Claude faked. Checks the gate (code and dates), the per-device limits, the
separate spend pool, that nothing from a CV is cached or written to disk,
that identifiers are removed before the AI call, and that the public scan is
unchanged.
"""
import io
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import types
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import redis

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    import app as app_module  # noqa: E402

from backend import ai_analyzer, ai_budget, ai_cache, clinic, keyword_engine  # noqa: E402
from backend.keyword_engine import CERTIFICATIONS, TECHNICAL_SKILLS  # noqa: E402
from backend.resume_parser import extract_text_from_pdf  # noqa: E402

app = app_module.app

CODE = 'TEST-CODE-77'
OPEN_ENV = {
    'CLINIC_ACCESS_CODE': CODE,
    'CLINIC_OPENS': '2000-01-01T00:00+00:00',
    'CLINIC_CLOSES': '2999-01-01T00:00+00:00',
    'FLASK_SECRET_KEY': 'test-secret-for-clinic',
    'ANTHROPIC_API_KEY': 'fake-key',
}
CV = ("Jane Example. Email jane@example.com, phone +99 12-345 6789, ID 123456-78-9012, "
      "passport A12345678. Data analyst 2019 - 2023 building dashboards with Python, SQL "
      "and Power BI for operations teams. Led a team of four analysts and gathered "
      "requirements from stakeholders. BSc Mathematics, Example University, 2018.")
JD = ("We are hiring a Business Analyst to gather requirements from stakeholders, model "
      "processes with BPMN, write user stories, and use SQL and Jira in an Agile team.")

SCAN_REPLY = json.dumps({
    "summary": "Fake summary", "strengths": ["a"], "critical_improvements": [],
    "keyword_suggestions": [], "rewrite_suggestions": [], "quick_wins": ["b"],
    "cover_letter_points": ["x", "y", "z"]})
REWRITE_REPLY = json.dumps({
    "summary": "Fake rewrite", "skills": ["SQL"],
    "experience": [{"heading": "Analyst", "bullets": ["Built dashboards"]}],
    "education": ["BSc"]})


class FakeClaude:
    def __init__(self):
        self.prompts = []
        self.messages = self
        self.rewrite_reply = None
        self.raise_error = None

    def create(self, model=None, max_tokens=None, messages=None, **_):
        prompt = messages[0]['content']
        self.prompts.append(prompt)
        if self.raise_error:
            raise self.raise_error
        text = (self.rewrite_reply or REWRITE_REPLY) if 'CV design template' in prompt else SCAN_REPLY
        return types.SimpleNamespace(
            content=[types.SimpleNamespace(type='text', text=text)],
            usage=types.SimpleNamespace(input_tokens=1000, output_tokens=500))


def _start_redis(socket_path):
    server = subprocess.Popen([
        'redis-server', '--port', '0', '--unixsocket', socket_path,
        '--save', '', '--appendonly', 'no',
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    client = redis.Redis(unix_socket_path=socket_path, decode_responses=True)
    for _ in range(200):
        try:
            client.ping()
            return server, client
        except redis.ConnectionError:
            time.sleep(.02)
    server.kill()
    raise RuntimeError('redis-server did not start')


class ClinicTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.server, cls.redis = _start_redis(os.path.join(cls.tmp, 'redis.sock'))

    @classmethod
    def tearDownClass(cls):
        cls.server.kill()
        cls.server.wait()

    def setUp(self):
        self.redis.flushdb()
        self.env = patch.dict(os.environ, OPEN_ENV)
        self.env.start()
        for name in ('CLINIC_DAILY_COST_LIMIT_USD', 'CLINIC_PEAK_COST_LIMIT_USD', 'CLINIC_PEAK_UNTIL',
                     'REDIS_URL', 'RENDER', 'CLINIC_TIPS'):
            os.environ.pop(name, None)
        clinic.init(self.redis)
        ai_budget.init(self.redis)
        ai_cache.init(self.redis)
        self.fake = FakeClaude()
        self.client_patch = patch.object(ai_analyzer, 'make_client', lambda key: self.fake)
        self.client_patch.start()
        app_module.limiter.reset()
        self.client = app.test_client()

    def tearDown(self):
        self.client_patch.stop()
        self.env.stop()
        clinic.init(None)
        ai_budget.init(None)
        ai_cache.init(None)

    def enter(self, client=None):
        client = client or self.client
        r = client.post('/api/clinic/enter', json={'code': CODE.lower().replace('-', ' - ')})
        self.assertEqual(r.status_code, 200)
        return r

    def scan(self, client=None, **extra):
        data = {'job_description': JD, 'resume_text': CV, 'role': 'ba'}
        data.update(extra)
        return (client or self.client).post('/api/clinic/scan', data=data)


class GateTests(ClinicTestCase):
    def test_closed_without_code_or_dates(self):
        for name in ('CLINIC_ACCESS_CODE', 'CLINIC_OPENS', 'CLINIC_CLOSES'):
            with self.subTest(missing=name), patch.dict(os.environ, {name: ''}):
                self.assertEqual(self.client.get('/clinic').status_code, 404)
                self.assertEqual(self.client.post('/api/clinic/enter', json={'code': CODE}).status_code, 404)
                self.assertEqual(self.scan().status_code, 404)

    def test_closed_outside_window(self):
        with patch.dict(os.environ, {'CLINIC_CLOSES': '2001-01-01T00:00+00:00'}):
            self.assertEqual(self.client.get('/clinic').status_code, 404)
        with patch.dict(os.environ, {'CLINIC_OPENS': '2998-01-01T00:00+00:00'}):
            self.assertEqual(self.client.get('/clinic').status_code, 404)
        opens = datetime(2031, 5, 10, tzinfo=timezone.utc)
        with patch.dict(os.environ, {'CLINIC_OPENS': '2031-05-10T00:00-05:00',
                                     'CLINIC_CLOSES': '2031-06-01T00:00-05:00'}):
            self.assertFalse(clinic.is_open(opens.replace(hour=4)))
            self.assertTrue(clinic.is_open(opens.replace(hour=5)))
            self.assertTrue(clinic.is_open(datetime(2031, 6, 1, 4, tzinfo=timezone.utc)))
            self.assertFalse(clinic.is_open(datetime(2031, 6, 1, 5, tzinfo=timezone.utc)))

    def test_short_code_counts_as_closed(self):
        with patch.dict(os.environ, {'CLINIC_ACCESS_CODE': 'abc'}):
            self.assertEqual(self.client.get('/clinic').status_code, 404)

    def test_page_is_private(self):
        r = self.client.get('/clinic')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers['X-Robots-Tag'], 'noindex, nofollow')
        self.assertIn('no-store', r.headers['Cache-Control'])
        body = r.get_data(as_text=True)
        self.assertIn('noindex', body)
        self.assertIn("We don't keep your CV.", body)
        for path in ('/robots.txt', '/sitemap.xml', '/', '/privacy'):
            self.assertNotIn('/clinic', self.client.get(path).get_data(as_text=True), path)

    def test_wrong_code_refused_and_right_code_sets_cookie(self):
        r = self.client.post('/api/clinic/enter', json={'code': 'WRONG-CODE'})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.scan().status_code, 401)
        r = self.enter()
        cookie = r.headers['Set-Cookie']
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Lax', cookie)
        self.assertEqual(self.scan().status_code, 200)

    def test_changing_the_code_signs_devices_out(self):
        self.enter()
        with patch.dict(os.environ, {'CLINIC_ACCESS_CODE': 'NEW-CODE-99'}):
            r = self.scan()
            self.assertEqual(r.status_code, 401)
            self.assertTrue(r.get_json()['reenter'])

    def test_forged_cookie_refused(self):
        self.client.set_cookie(clinic.COOKIE_NAME, 'v1.' + '0' * 32 + '.32472144000.' + '0' * 64)
        self.assertEqual(self.scan().status_code, 401)

    def test_wrong_codes_limited_but_right_codes_are_not(self):
        for _ in range(45):
            self.client.post('/api/clinic/enter', json={'code': CODE})
        for _ in range(300):
            self.client.post('/api/clinic/enter', json={'code': 'WRONG-CODE'})
        self.assertEqual(self.client.post('/api/clinic/enter', json={'code': 'WRONG-CODE'}).status_code, 429)


class ScanTests(ClinicTestCase):
    def test_identifiers_removed_before_ai(self):
        self.enter()
        r = self.scan()
        self.assertEqual(r.status_code, 200)
        prompt = self.fake.prompts[-1]
        for secret in ('jane@example.com', '12-345 6789', '123456-78-9012', 'A12345678'):
            self.assertNotIn(secret, prompt)
            self.assertNotIn(secret, r.get_json()['resume_text'])
        self.assertIn('2019 - 2023', prompt)
        self.assertIn('TARGET ROLE: The user is aiming for this kind of role: Business analyst.', prompt)
        # The local formatting check reads the original, so no "add an email" fix.
        titles = [f.get('title', '') for f in r.get_json()['ranked_fixes']]
        self.assertNotIn('No email address detected', titles)

    def test_nothing_cached_and_clinic_pool_billed(self):
        self.enter()
        with patch.object(ai_cache, 'cache_set') as cache_set, patch.object(ai_cache, 'cache_get') as cache_get:
            self.scan()
            self.client.post('/api/clinic/rewrite', json={'resume_text': CV, 'job_description': JD})
        cache_set.assert_not_called()
        cache_get.assert_not_called()
        self.assertEqual(ai_budget.get_daily_usage()['calls'], 0)
        self.assertEqual(ai_budget.get_daily_usage(ai_budget.CLINIC)['calls'], 2)
        self.assertEqual(self.redis.keys('resumeradar:ai_cache:*'), [])
        for key in self.redis.keys('*'):
            value = self.redis.get(key) if self.redis.type(key) == 'string' else ''
            self.assertNotIn('Data analyst', value or '', key)

    def test_upload_parsed_in_memory(self):
        from docx import Document
        buf = io.BytesIO()
        doc = Document()
        doc.add_paragraph(CV)
        doc.save(buf)
        self.enter()
        with patch('werkzeug.datastructures.FileStorage.save') as save, \
                patch('werkzeug.wrappers.request.default_stream_factory') as spill:
            r = self.client.post('/api/clinic/scan', data={
                'job_description': JD, 'resume_file': (io.BytesIO(buf.getvalue()), 'cv.docx')})
        self.assertEqual(r.status_code, 200, r.get_json())
        save.assert_not_called()
        # Werkzeug's default would spool an upload over 500 KB to disk.
        spill.assert_not_called()
        self.assertNotIn('jane@example.com', self.fake.prompts[-1])

    def test_a_cv_over_the_limit_is_refused_before_the_clean_up(self):
        from docx import Document
        buf = io.BytesIO()
        doc = Document()
        doc.add_paragraph('Python and SQL. ' * 4000)
        doc.save(buf)
        self.enter()
        with patch.object(clinic, 'remove_identifiers') as clean_up:
            r = self.client.post('/api/clinic/scan', data={
                'job_description': JD, 'resume_file': (io.BytesIO(buf.getvalue()), 'cv.docx')})
            self.assertIn('more text than a CV', r.get_json()['error'])
            r = self.client.post('/api/clinic/rewrite', json={'resume_text': 'Python ' * 9000, 'job_description': JD})
            self.assertEqual(r.status_code, 400)
        clean_up.assert_not_called()

    def test_daily_device_limit_and_separate_devices(self):
        self.enter()
        for i in range(clinic.DAILY_LIMITS['scan']):
            self.assertEqual(self.scan().status_code, 200, i)
        r = self.scan()
        self.assertEqual(r.status_code, 429)
        self.assertTrue(r.get_json()['limit'])
        other = app.test_client()
        self.enter(other)
        self.assertEqual(self.scan(other).status_code, 200)

    def test_failed_ai_gives_the_go_back(self):
        self.enter()
        self.redis.set(f'{ai_budget.CLINIC.cost_prefix}{ai_budget._today_key()}', '999', ex=60)
        for _ in range(clinic.DAILY_LIMITS['scan'] + 2):
            r = self.scan()
            self.assertEqual(r.status_code, 200)
            self.assertFalse(r.get_json()['ai_suggestions']['ai_powered'])

    def test_rewrite(self):
        self.enter()
        r = self.client.post('/api/clinic/rewrite', json={'resume_text': CV, 'job_description': JD, 'role': 'ai'})
        self.assertEqual(r.status_code, 200)
        sections = r.get_json()['sections']
        self.assertEqual(sections['skills'], ['SQL'])
        self.assertNotIn('jane@example.com', self.fake.prompts[-1])
        for _ in range(clinic.DAILY_LIMITS['rewrite'] - 1):
            self.client.post('/api/clinic/rewrite', json={'resume_text': CV, 'job_description': JD})
        self.assertEqual(self.client.post('/api/clinic/rewrite',
                                          json={'resume_text': CV, 'job_description': JD}).status_code, 429)

    def test_clinic_scans_not_in_public_count(self):
        before = self.client.get('/api/scan-count').get_json()
        self.enter()
        self.assertEqual(self.scan().status_code, 200)
        self.assertEqual(self.client.get('/api/scan-count').get_json(), before)

    def test_paid_but_unusable_rewrite_keeps_the_go(self):
        self.enter()
        self.fake.rewrite_reply = 'no json here'
        codes = [self.client.post('/api/clinic/rewrite', json={'resume_text': CV, 'job_description': JD}).status_code
                 for _ in range(5)]
        self.assertEqual(codes, [500, 500, 500, 429, 429])
        self.assertEqual(ai_budget.get_daily_usage(ai_budget.CLINIC)['calls'], 3)
        self.assertTrue(app_module._clinic_counts_towards_ip_limit(app.response_class(status=500)))

    def test_paid_but_failed_scan_keeps_the_go(self):
        self.enter()
        self.fake.raise_error = TimeoutError('slow')
        for _ in range(clinic.DAILY_LIMITS['scan']):
            r = self.scan()
            self.assertEqual(r.status_code, 200)
            self.assertFalse(r.get_json()['ai_suggestions']['ai_powered'])
            self.assertNotIn('unbilled', r.get_json()['ai_suggestions'])
        self.assertEqual(self.scan().status_code, 429)

    def test_entering_again_keeps_the_same_device(self):
        self.enter()
        for _ in range(clinic.DAILY_LIMITS['rewrite']):
            self.client.post('/api/clinic/rewrite', json={'resume_text': CV, 'job_description': JD})
        r = self.enter()
        self.assertNotIn('Set-Cookie', r.headers)
        self.assertEqual(self.client.post('/api/clinic/rewrite',
                                          json={'resume_text': CV, 'job_description': JD}).status_code, 429)

    def test_rewrites_capped_across_the_code(self):
        self.enter()
        with patch.object(clinic, 'CODE_DAILY_REWRITE_LIMIT', 2):
            for _ in range(2):
                self.assertEqual(self.client.post('/api/clinic/rewrite',
                                                  json={'resume_text': CV, 'job_description': JD}).status_code, 200)
            other = app.test_client()
            self.enter(other)
            self.assertEqual(other.post('/api/clinic/rewrite',
                                        json={'resume_text': CV, 'job_description': JD}).status_code, 429)

    def test_busy_returns_503_and_gives_go_back(self):
        self.enter()
        with patch.object(clinic, 'AI_SLOT_WAIT_SECONDS', 0.01):
            held = [clinic._slots.acquire() for _ in range(clinic.AI_SLOTS_PER_WORKER)]
            try:
                r = self.scan()
            finally:
                for _ in held:
                    clinic._slots.release()
        self.assertEqual(r.status_code, 503)
        self.assertTrue(r.get_json()['busy'])
        day = clinic._day()
        self.assertEqual(sum(int(self.redis.get(k)) for k in self.redis.keys(f'resumeradar:clinic:scan:{day}:*')), 0)

    def test_busy_answers_do_not_use_the_room_ip_limit(self):
        self.enter()
        r = app_module._clinic_counts_towards_ip_limit
        self.assertFalse(r(app.response_class(status=503)))
        self.assertFalse(r(app.response_class(status=429)))
        self.assertFalse(r(app.response_class(status=401)))
        self.assertTrue(r(app.response_class(status=200)))
        with patch.object(clinic, 'AI_SLOT_WAIT_SECONDS', 0.001):
            held = [clinic._slots.acquire() for _ in range(clinic.AI_SLOTS_PER_WORKER)]
            try:
                for _ in range(605):
                    self.assertEqual(self.scan().status_code, 503)
            finally:
                for _ in held:
                    clinic._slots.release()
        self.assertEqual(self.scan().status_code, 200)

    def test_fails_closed_without_redis_where_expected(self):
        self.enter()
        clinic.init(None)
        with patch.dict(os.environ, {'REDIS_URL': 'redis://example.invalid'}):
            self.assertEqual(self.scan().status_code, 429)


class BudgetPoolTests(ClinicTestCase):
    def test_clinic_limit_defaults_peak_and_ceiling(self):
        self.assertEqual(ai_budget._get_clinic_cost_limit(), 3.00)
        with patch.dict(os.environ, {'CLINIC_DAILY_COST_LIMIT_USD': 'nan'}):
            self.assertEqual(ai_budget._get_clinic_cost_limit(), 3.00)
        with patch.dict(os.environ, {'CLINIC_DAILY_COST_LIMIT_USD': '500'}):
            self.assertEqual(ai_budget._get_clinic_cost_limit(), 10.00)
        with patch.dict(os.environ, {'CLINIC_PEAK_COST_LIMIT_USD': '10', 'CLINIC_PEAK_UNTIL': '2031-05-15T00:00-05:00'}):
            self.assertEqual(ai_budget._get_clinic_cost_limit(datetime(2031, 5, 14, tzinfo=timezone.utc)), 10.00)
            self.assertEqual(ai_budget._get_clinic_cost_limit(datetime(2031, 5, 16, tzinfo=timezone.utc)), 3.00)
        with patch.dict(os.environ, {'CLINIC_PEAK_COST_LIMIT_USD': '10', 'CLINIC_PEAK_UNTIL': 'soon'}):
            self.assertEqual(ai_budget._get_clinic_cost_limit(), 3.00)

    def test_clinic_spend_does_not_touch_public_budget(self):
        self.redis.set(f'{ai_budget.PUBLIC.cost_prefix}{ai_budget._today_key()}', '999', ex=60)
        self.enter()
        r = self.scan()
        self.assertTrue(r.get_json()['ai_suggestions']['ai_powered'])

    def test_public_scan_unchanged(self):
        with patch.object(ai_budget, 'billed_create', wraps=ai_budget.billed_create) as billed:
            r = self.client.post('/api/scan', data={'job_description': JD, 'resume_text': CV})
        self.assertEqual(r.status_code, 200)
        self.assertIs(billed.call_args.kwargs['pool'], ai_budget.PUBLIC)
        prompt = self.fake.prompts[-1]
        self.assertNotIn('TARGET ROLE', prompt)
        self.assertIn('jane@example.com', prompt)
        self.assertEqual(ai_budget.get_daily_usage()['calls'], 1)
        self.assertEqual(ai_budget.get_daily_usage(ai_budget.CLINIC)['calls'], 0)


def first_rules(text):
    """The clean-up as it was first written, which is slow on long runs. The
    one change: two or more rising round figures ("45000-60000") aren't a phone number."""
    def labelled(match):
        return match[0] if len(re.sub(r'\D', '', match[2])) < 5 else match[1] + clinic.REMOVED

    def phone(match):
        groups = re.findall(r'\d+', match[0])
        rising = all(int(a) < int(b) for a, b in zip(groups, groups[1:]))
        if not 9 <= len(''.join(groups)) <= 15 or all(len(g) <= 2 or re.fullmatch(r'(?:19|20)\d\d', g) for g in groups) \
                or rising and re.fullmatch(r'[1-9]\d{1,3}[05]00(?:[ \-]{1,3}[1-9]\d{1,3}[05]00)+', match[0]):
            return match[0]
        return clinic.REMOVED

    for pattern, becomes in (
            (r"[A-Za-z0-9._%+'\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", clinic.REMOVED),
            (r'(?i)(\b(?:passport|nric|ic|nin|id)(?:\s*card)?(?:\s*(?:no\.?|number|num|#))?\s*[:.#\-]?\s*)'
             r'([A-Za-z]{0,2}[- ]?\d[\d \-]{3,14}\d[A-Za-z]?)(?![A-Za-z0-9])', labelled),
            (r'(?<![\d+])\d{6}[- ]?\d{2}[- ]?\d{4}(?!\d)', clinic.REMOVED),
            (r'(?<![A-Za-z0-9])(?:[A-Z]{1,2}[- ]?|[a-z]{1,2})\d{6,9}[A-Za-z]?(?![A-Za-z0-9])', clinic.REMOVED),
            (r'(?<![\w+])\+?\(?\d[\d \t().\-]{6,}\d(?!\w)', phone)):
        text = re.sub(pattern, becomes, text)
    return text


class IdentifierTests(unittest.TestCase):
    def test_removed(self):
        for text in ('me@x.com', '+99 12-345 6789', '012-3456789', '(020) 7946 0958',
                     '123456-78-9012', '123456789012', 'A12345678', 'AB1234567', 'a12345678',
                     'P 12345678', "Jane.O'Neil@example.com", '+447700900123', 'S1234567D'):
            self.assertEqual(clinic.remove_identifiers(text), clinic.REMOVED, text)
        for text, kept in (('Passport No: A 12345678', 'Passport No: '), ('passport a12345678', 'passport '),
                           ('Passport A1234 5678', 'Passport '), ('NRIC: 123456-78-9012', 'NRIC: '),
                           ('ID 1234 5678 9', 'ID '), ('ID card number: S1234567D', 'ID card number: ')):
            self.assertEqual(clinic.remove_identifiers(text), kept + clinic.REMOVED, text)
        for text, want in (('Tel (+44 20 7946 0958)', 'Tel ([removed])'), ('(07700 900123)', '([removed])')):
            self.assertEqual(clinic.remove_identifiers(text), want, text)

    def test_table_cells_and_forms(self):
        for text in ('Passport No | 1234567', 'NRIC: | 1234567 | British', 'ID | 7654321', 'I.C. No. | 123456-78',
                     'Passport | No | 1234 567', 'Passport No. (if any) | 1234567', 'Passport (UK): 1234567',
                     'Identity card no: 1234567', 'National ID number: 12.345.678', 'Passport No: C01X00T47',
                     'National Insurance: QQ 12 34 56 C', 'NI number: QQ 12 34 56 C', 'NINO: QQ 12 34 56 C',
                     'Passport No: (1234567)', 'Passport: British, 1234567', 'Passport No: United Kingdom 1234567',
                     'Passport - British - 1234567', 'ID No: 1985 2003', 'ID No: 12-2034-05', 'ID No: 20 19 2019',
                     'Passport No | 123 | 456 | 789', 'NIN | QQ | 12 | 34 | 56 | C', 'Name | Passport No\nJane | 12 34 56 78',
                     'Passport No:\nJane\nA1234 5678', 'Passport No:\nJane\nAB 12 34 56 C',
                     'IC A1234567 123456-78-9012', 'ID | 7654000', 'I/C No: 1234567', 'I/C | 1234567',
                     'Passport Details: 1234567', 'Passport (German) No: C01X00T47', 'No. Kad Pengenalan: 1234567',
                     'Name | Passport (German) No\nJane | C01X00T47',
                     'NRIC:\nJane\n1234567.', 'ID No: 1234\u00a05678', 'ID No: 1234\u20115678',
                     'ID No: 1234–5678',
                     'Passport No | 1 | 2 | 3 | 4 | 5 | 6 | 7', 'ID No | 85 05 78 12', 'Passport No:\n\n1234567',
                     'Name | Passport No | Nationality\nJane Sample | 1234567 | British',
                     'Passport No:\nNationality:\n 1234567 \nBritish', '1234567\nNRIC', 'ID NRIC123456-78-9012', 'IDNo.1234567', 'IDA1234567', 'National ID | Name\n1234567 | Jane'):
            left = clinic.remove_identifiers(text)
            self.assertEqual((clinic.REMOVED in left, re.findall(r'\d', left)), (True, []), text)
        self.assertEqual(clinic.remove_identifiers('Passport No: | 1234567 | British\nPython'),
                         f'Passport No: | {clinic.REMOVED} | British\nPython')
        for after in (',12 High Street', '. 2019 - 2023 Engineer', ' B.Sc Computing', ' A Levels', ' R, Python', ', 45% growth'):
            self.assertEqual(clinic.remove_identifiers('Passport No: 1234567' + after), f'Passport No: {clinic.REMOVED}{after}')

    def test_table_cells_kept(self):
        for text in ('ID | 2015 - 2019', 'Passport | 2019 | 2023', 'Passport: 12/05/2030', 'ID | 45%', 'ID | 99.999%',
                     'IC design | 12 people', 'Passport applications | 15000', 'Handled 12000 passport applications',
                     'Passport Office, handled 12000 applications', 'IC design\nChips | 120000', 'Units\n120000',
                     'Passport No:\n2015 - 2019', 'Passport | Yes | 2019 | 2023', 'identity 20 000',
                     'Digital Identity | ISO27001 | AWS', 'Digital identity: 15000 users', 'ID: managed 12000 users',
                     'Passport: British\nISO27001\nBudget | 1500000\n12 05 2019\n01/2019',
                     'Passport: British\nBSc | 2019/2020\n2015-16, BSc\n2015–16\n2018 2019 2020\n2015-16 2016-17\n12500 Customers',
                     'Passport: British\nR | 10 | C | 8 | Go | 9 | ML | 7\nGCSE | 9 | 8 | 8 | 7 | 7\nSales | 120 | 135 | 150',
                     'Passport: British\n200-301 | CCNA\n27001\nGPA | 3.75/4.00\n12500 | tickets', 'Officer i/c 12000 staff',
                     'IC | 10 | C | 8 | Go | 9', 'NRIC No |\nJane\nML 2444 3874', 'Nationality | ID\nBritish | SC-900 850',
                     'Belfast, NI | 12500 orders', 'ID | Yes\nSC-900 850\n1234567 orders shipped', 'Passport Details:\nML 2557 5/5\nC#', 'ID card:\nML | 1 | 2007 | C++',
                     'ID card:\nQA 2015 C#', 'ID | 2019/2020', 'ID | 2015-16',
                     'PAYE and National Insurance\n25000 employees', 'National Insurance: 15000 employees', 'National Insurance | 1250000',
                     'Passport: valid\nTeam | 12\n01/2019 - 03/2023\n85.5 90.2 77.1\n2019-05'):
            self.assertEqual(clinic.remove_identifiers(text), text, text)

    def test_id_that_starts_like_a_skill(self):
        for prefix in sorted(term.upper() for term in TECHNICAL_SKILLS | {'ml'} if len(term) < 3 and term.isalpha()):
            for text in ('Passport No:\n{} 1234567', 'Passport No:\n{} 123 4567', 'Passport | {} | 1 | 2 | 3 | 4 | 5 | 6 | 7',
                         'Name | Passport No\nJane | {} 1234567', 'Passport No | {}1234567'):
                text = text.format(prefix)
                self.assertFalse(re.search(r'\d', clinic.remove_identifiers(text)), text)
        for text in ('NI number:\nJS 12 34 56 C', 'NI: QQ 12 34 56 C', 'NI QQ 12 34 56 C', 'NI | QQ123456C', 'Passport - British | 1234567',
                     'Name | ID No\nJane | AB-123 4567', 'Passport: R 1234 5'):
            self.assertFalse(re.search(r'\d', clinic.remove_identifiers(text)), text)
        for text in ('Passport: 1234567 C#', 'ID card:\n1 | 234 | 567 | C++'):
            self.assertRegex(clinic.remove_identifiers(text), r'^\D+\[removed\] (\| )?C(#|\+\+)$')

    IDS = ('1234567', '12345678', 'A1234567', 'AB1234567', 'A1234 5678', 'S1234567D', 'C01X00T47', '123456-78-9012',
           '123456789012', '1234 5678 9012', '12.345.678-9', '12 34 56 78', 'QQ 12 34 56 C', 'QQ123456C', '1234-5678')
    LABELS = ('Passport', 'Passport No', 'passport no.', 'PASSPORT NUMBER', 'Passport (UK)', 'Passport (German) No',
              'Passport Details', 'Passport No. (if any)', 'NRIC', 'NRIC No', 'IC', 'IC No', 'I.C. No.', 'I/C No', 'ID', 'ID No',
              'ID card number', 'National ID', 'National ID number', 'Identity card', 'Identification No', 'MyKad',
              'No. Kad Pengenalan', 'NIN', 'NINO', 'NI number', 'National Insurance', 'National Insurance No')

    def test_every_labelled_id_goes(self):
        for label in self.LABELS:
            for number in self.IDS:
                if label == 'National Insurance' and number.isdigit():   # has letters in it
                    continue
                for layout in ('{}: {}', '{} {}', '{}{}', '{}: {}+', '{}: {}, British', '{} - {}', '{}:\n{}', '{}\n\n{}', '{} | {}', '{}: | {} | British',
                               'Name | {} | Nationality\nJane | {} | British', 'Name\n{}\nNationality\nJane\n{}\nBritish'):
                    text = layout.format(label, number)
                    self.assertFalse(re.search(r'\d', clinic.remove_identifiers(text)), text)

    def test_every_skill_and_certification_stays(self):
        """A label elsewhere in the CV changes nothing beside them."""
        terms = sorted(TECHNICAL_SKILLS | CERTIFICATIONS)
        short = [term for term in terms if len(term) < 4 or re.search(r'\d', term)]
        for after in ('', ' 2023', ' - 2023', ' 03/2023', ' (2023)', ' 2021 2022', ' 2019 - 2023', ' 2019-23', ' | 2023', ' | 9',
                      ' | 9/10', ' | 85%', ' 850', ' | 850 | 2023', ' 5486', ' | 10 | 8 | 9'):
            rows = [term + after for term in terms] + [term.upper() + after for term in terms]
            rows += [f'{one}{after} | {two}{after}' for one, two in zip(terms, terms[1:])]
            alone = clinic.remove_identifiers('\n'.join(rows))
            for row, cleaned in zip(rows, alone.split('\n')):
                if 'entra id' not in row.lower():   # "ID" is a label itself
                    self.assertEqual(cleaned, row)
            for label in ('Passport: British', 'Passport No: A1234567', 'NRIC: S1234567D', 'ID | Yes', 'ID card: yes',
                          'Passport Details:', 'Passport No |', 'IC |', 'NI number:'):
                self.assertEqual(clinic.remove_identifiers(label + '\nSkills\n' + '\n'.join(rows)).split('\nSkills\n')[1],
                                 alone, label + after)
                for term in short:   # with nothing between them
                    row = term.upper() + after
                    self.assertEqual(clinic.remove_identifiers(f'{label}\n{row}').split('\n', 1)[1],
                                     clinic.remove_identifiers(row), label + ' / ' + row)

    # Words that turn up around contact details and ID numbers, joined at random.
    WORDS = ('passport', 'Passport No:', 'NRIC', 'ID', 'IC', 'No', 'NIN', 'Tel', 'Mobile:', 'number', 'card', ':', '#', '|', '\n', ' ', ' ',
             '-', '\u2013', '/', '.', '+', '(', ')', '12345678', '1234567', '1234567 R', 'A1234567', 'S12', 'ML 49-07', 'R 1234', 'GO 12-345-678',
             'c', '2019', '12', '0', '07', 'a', 'R', 'B.Sc', '15000', '45%', 'Jane', 'Python', 'me@example.com', 'jos\u00e9@example.com',
             '+44 7700 900123', '07700900456', '7946 0958', '123456-78-9012', 'QQ 12 34 56 C', '85.5', '234', '\u00a0', '\u200b', 'C++', 'employees')

    def test_nothing_the_first_rules_removed_is_kept(self):
        choose = random.Random(1)
        for _ in range(20_000):
            text = ''.join(choose.choice(self.WORDS) + choose.choice(('', ' ')) for _ in range(choose.randint(2, 9)))
            before, now = first_rules(text), clinic.remove_identifiers(text)
            for kind in (r'\d', '@'):
                self.assertLessEqual(len(re.findall(kind, now)), len(re.findall(kind, before)), (text, before, now))

    def test_letters_around_a_labelled_number(self):
        for label in ('Passport No:\n{}', 'NRIC\n{}', 'ID No: {}', 'IC No | {}'):
            for before in ('', 'R ', 'GO ', 'AI ', 'QA ', 'ML ', 'A', 'a', 'QQ '):
                for number in ('1234567', '12345678', '1234 5678', '1234-5678', '12-345-678', '12 34 56 78'):
                    for after in ('', ' R', ' R, Python', ' A Levels', ' B.Sc', 'D', ', C++', '%'):
                        if after == '%' and '|' in label:   # a table of results
                            continue
                        text = label.format(before + number + after)
                        left = clinic.remove_identifiers(text)
                        self.assertFalse(re.search(r'\d', left), (text, left))
                        if after[:1] in (' ', ','):
                            self.assertTrue(left.endswith(after), (text, left))

    PHONES = ('07700900123', '07700 900123', '07700 900 123', '020 7946 0958', '(020) 7946 0958', '01632 960123', '012-345 6789',
              '+44 7700 900123', '+447700900123', '+44 (0)7700 900123', '+60 12-345 6789', '+33 6 12 34 56 78', '06 12 34 56 78')

    def assertAllGone(self, text, but=''):
        """No figures left except the ones in `but`, which must all be there."""
        left = clinic.remove_identifiers(text)
        self.assertIn(clinic.REMOVED, left, text)
        self.assertEqual(re.findall(r'\d', left), re.findall(r'\d', but), (text, left))

    def test_phone_layouts(self):
        for phone in self.PHONES:
            for gap in (' ', '-', '.', '\u2013', '\u2014', '\u2212', '\u2011', '\u00a0', '\u2009', '\u202f', '\u200b', ' \u2013 ', '/'):
                number = re.sub('[ -]', gap, phone)
                for layout in ('{}', '{}.', 'Tel: {}', 'Tel{}', 'Mobile{}', 'M:{}', '{}Email', '{}m', '({})', 'Jane | {} | Leeds',
                               'Phone:\n{}', '\u202a{}\u202c'):
                    self.assertAllGone(layout.format(number))
                for two in ('{0} {0}', '{0}  {0}', '{0}, {0}', '{0}/{0}', '{0} / {0}', '{0} - {0}', '{0}\t{0}', '{0}\n{0}', '{0} | {0}',
                            '{0} or {0}', 'Tel{0} {0}Email', '{0} {0} {0}'):
                    self.assertAllGone(two.format(number))
                self.assertAllGone(f'{number}\n2019 - 2023 Engineer', '20192023')
        for text in ('555-123-4567 555-765-4321', '(555) 123-4567 (555) 765-4321', '7700 900123 7700 900456', 'Tel: 9123 4567',
                     'Phone | 9123 4567', 'Phone | 0 | 7 | 7 | 0 | 0 | 9 | 0 | 0 | 1 | 2 | 3', '+44 7700\n900123',
                     '07700900123+447700900456', '\uff0b44 7700 900123', '07700 900123x'):
            self.assertAllGone(text)
        for text, want in (('+44 7700 900123 2019 - 2023', '[removed] 2019 - 2023'), ('EC2 07700 900123', 'EC2 [removed]'),
                           ('ISO 27001 07700 900123', 'ISO 27001 [removed]'), ('AZ-104 07700 900123', 'AZ-104 [removed]'),
                           ('07700 900123 07700 900456 5G', '[removed] [removed] 5G'), ('Tel07700900123', 'Tel[removed]'),
                           ('Java 17 07700 900123 2019 - 2023', 'Java 17 [removed] 2019 - 2023')):
            self.assertEqual(clinic.remove_identifiers(text), want, text)

    def test_email_layouts(self):
        for text in ('jos\u00e9.garc\u00eda@example.com', 'jose\u0301@example.com', 'M\u00fcller@example.com', 'jane@m\u00fcller.example',
                     '\u0142ukasz@example.com', '\u03bd\u03af\u03ba\u03bf\u03c2@example.com', '\u0438\u0432\u0430\u043d@example.com', 'o\u2019neil@example.com', 'jane\uff20example.com',
                     'ja\u00adne@exam\u200bple.com', 'jane.doe@\nexample.com', 'jane (at) example (dot) com',
                     'jane[at]example.com'):
            self.assertEqual(clinic.remove_identifiers(text), clinic.REMOVED, text)
            self.assertEqual(clinic.remove_identifiers(f'Python, {text}, SQL'), f'Python, {clinic.REMOVED}, SQL', text)
        for text in ('Developer @ Booking.com', 'Python (at) Acme.com', 'Lead @ Acme', 'Python@ Booking.com', 'caf\u00e9 manager'):
            self.assertEqual(clinic.remove_identifiers(text), text, text)

    def test_national_numbers_without_a_label(self):
        for prefix in ('QQ', 'AB', 'JS'):
            for gap in ('', ' ', '  ', '\t', '-', '\u2009', '\u2013', ' - '):
                number = gap.join((prefix, '12', '34', '56', 'C'))
                for layout in ('{}', 'Jane | {} | Leeds', '({})', '{} 2019 - 2023', '{} {}'):
                    text = layout.format(number, number)
                    self.assertAllGone(text, '20192023' if '2019' in layout else '')
        for text in ('123456\u201378\u20139012', '123456 - 78 - 9012', '123456\u200978\u20099012', 'A1234567British',
                     'NationalityA1234567'):
            self.assertAllGone(text)
        for text in ('AI 10 20 30 C', 'ML 10 20 30 C 8', 'JS 10 20 30 C++', 'JS 10 20 30 C#'):
            self.assertEqual(clinic.remove_identifiers(text), text, text)

    def test_figures_beside_contact_details_kept(self):
        for text in ('2019\u20132023 2015\u20132019', '01/2019 \u2013 03/2023 01/2015 \u2013 12/2018', '0800-1600 1600-2400 0000-0800',
                     'ISO 27001 9001 14001 20000', 'ISO 9001 27001', 'C++11 2014 2017 2020', 'Auth0 2019 2020 2021', 'Auth0 5486 1234',
                     '802.11 04/2006\u201312/2016', '120 000 \u2013 150 000', 'Mobile: 1250000 users', 'Mobile 2019 - 2023',
                     'Mobile | 850 | 2023', '+15% 2019 - 2023', 'Sales 12500 13400 15600 17800', 'AZ-104 850 2023',
                     'Java 17 0900-1700 0900-1700', 'Python 3.11 3.12 3.13'):
            self.assertEqual(clinic.remove_identifiers(text), text, text)

    def test_work_figures_kept(self):
        for text in ('2023-01-05 0900-1700', '06/19 12500 users', '06/19 - 07/21 12500 users', 'WhatsApp 1250450 messages sent',
                     'Handled phone number 1250450 records', 'Mobile phone 1 234 567 units', 'Phone - 2019 - 2023',
                     'Passport: British\nRevenue | 1234567\nCost | 2345678', 'ID card no:\nJane\nwindows11server2019',
                     'Raised USD150000000', 'Budget 150000000GBP', 'USD150250450', 'Sales 850 920 1050 1200 1350 1500',
                     'Units: 120 450 3000 3500 4200 5100', 'Visits 92140 68135 64742 68752', '7500 800 900 1000 1200', 'Exam results\nEC 65 70 72 A\nMA 81 76 90 A',
                     'Passport: processed 1250450 applications', 'ID: checked 1250450 records', 'Engineer (at) example.com',
                     'British passport\nTurnover\n1250450', 'ID card no:\nServer | 10.20.30.40', 'Node.js (at) Example.com', 'Developer[at]Example.com',
                     'Course marks\nCS 72 68 75 A', 'CS 72 68 75 A, MA 60 61 62 B', 'Mobile: 1250450 downloads', 'WhatsApp: 1200 1300 messages',
                     'Telephone | 5 | 4 | 5 | 5 | 4 | 5 | 4 | 5', 'Grade A\u2013100000', '+12 000\u201315 000 users', '+120 000/150 000 users',
                     'Case 01/2019/12345', 'Ref 001/2019/0045'):
            self.assertEqual(clinic.remove_identifiers(text), text, text)

    def test_broken_across_lines(self):
        """A narrow column breaks an address at any point."""
        for address in ('jane.sample@example-mail.com', 'jane@example.com', 'jane_99@example.co.uk'):
            start = address.index('@')
            for at in range(start, len(address)):
                for gap in ('\n', '\r\n', '\n  '):
                    left = clinic.remove_identifiers(f'Python\n{address[:at]}{gap}{address[at:]}\nSQL')
                    self.assertNotIn('@', left, address[:at])
                    self.assertNotIn(address[:start], left, address[:at])
                    self.assertTrue(left.startswith('Python\n[removed]') and left.endswith('\nSQL'), left)
        for number in ('900101-14-5678', '012-345-6789', '+60-12-345-6789'):
            for at in (i + 1 for i, sign in enumerate(number) if sign == '-' and i > 4):
                for layout in ('{}', 'IC No: {}', 'IC No:\n{}', 'Python\n{}\nSQL'):
                    self.assertAllGone(layout.format(number[:at] + '\n' + number[at:]))
        for text in ('Engineer@acme\nNode.js', 'Team lead\nAcme.com', '2019-\n2023', '01/2019-\n03/2023'):
            self.assertEqual(clinic.remove_identifiers(text), text, text)

    def test_ids_with_letters_among_the_figures(self):
        choose = random.Random(2)
        for size in (8, 9, 10):
            for _ in range(300):
                number = ''.join(choose.choice('CFGHJKLMNPRTVWXYZ0123456789') for _ in range(size - 1)) + choose.choice('0123456789')
                for layout in ('Passport No: {}', 'Passport: {}', 'My passport number is {}', 'UK passport {}', 'Passport holder: {}', 'No. K/P: {}', 'ID card number {}', 'Passport No | {}', 'Passport No:\n{}', 'NRIC: {}, British'):
                    left = clinic.remove_identifiers(layout.format(number))
                    self.assertNotIn(number[-4:], left, layout.format(number))
                    self.assertIn(clinic.REMOVED, left)
        for text in ('Passport No: ABCDE1234F', 'Passport No ____ ABCDE1234F', 'Passport No: c4vklftk9', 'Passport No | Nationality\nC4VKLFTK9 | German'):
            self.assertNotRegex(clinic.remove_identifiers(text), r'\d', text)

    def test_any_mark_after_a_label(self):
        for mark in ('.' * 10, '.' * 40, '\u2026', '_' * 12, '\u2116', '\u2116:', 'N\u00ba', 'n\u00b0', '\uff1a', '::', ':-', '->', '\u2192', '=>', '~', '\u2022', '/',
                     '[', '"', "'", '\u201c', '\u2018', '*', '**', '<', '{', '`', '\\', ';', ',', '- -', ' | ', '\t\t'):
            for label in ('Passport No', 'Passport', 'IC No', 'ID number', 'NRIC'):
                for number in ('76543210', 'A7654321', '7654 3210', '900101-14-5678'):
                    for text in (f'{label} {mark} {number}', f'{label} {mark}{number}', f'{label} {mark}\n{number}'):
                        self.assertAllGone(text)
            self.assertAllGone(f'Tel {mark} 9123 4567')

    def test_figures_kept_once_a_label_is_answered(self):
        figures = 'Revenue | 1250750\n85 90 78 92 88 76\nCost | 2345678'
        for label in ('IC No | 900101-14-5678', 'IC No 900101-14-5678', 'IC No: 900101-14-5678', 'IC No:\n900101-14-5678',
                      'Passport No | A1234567 | British', 'Passport\nA1234567', 'ID card: 12345678', 'Passport No .... 76543210', 'Name | IC No | DOB\nJane | 900101-14-5678 | 01/01/1990', 'IC No | Name\n900101-14-5678 | Jane',
                      'Responsible for ID card issuance', 'Checked passport details', 'British passport', 'Passport: British'):
            self.assertTrue(clinic.remove_identifiers(f'{label}\n{figures}').endswith(figures), label)
        for label in ('Email\nPassport No\njane@example.com', 'Phone\nPassport No\n07700 900123', 'IC No | Passport No\n900101-14-5678 | British',
                      'Email | Passport No\njane@example.com | British'):
            self.assertAllGone(f'{label}\n12345678')

    def test_national_number_after_an_ordinary_word(self):
        for word in ('Key results: cut costs by a third', 'Module lead', 'Credit score work', 'Top marks at school', 'Grade seven piano'):
            self.assertAllGone(f'{word}\nAB 12 34 56 C')

    def test_figures_that_end_in_00_beside_contact_words(self):
        for text in ('Ph: {}', 'M: {}', 'Contact: {}', 'Call {}', 'WhatsApp/Call: {}', 'Emergency contact {}', 'Mobile number is {}',
                     'Phone - India: {}', 'Mobile India {}', 'Jane | {} | jane@example.com', '{} (mobile)', 'Mobile:\n{}', 'Mobile: 98100-45601, {}', '{}'):
            for number in ('98100-45600', '95000-98500'):
                if text != '{}' or number == '98100-45600':
                    self.assertNotIn(number, clinic.remove_identifiers(text.format(number)), text)
        self.assertNotRegex(clinic.remove_identifiers('Tel: 98100-45600 / 98200-45700'), r'\d')

    def test_work_words_around_an_at_sign_kept(self):
        for text in ('Frontend developer, React.js @ shopify.com', 'Vue.js @ example.com', 'ASP.NET @ example.com', '2019-2021 @ example.com',
                     '2016-19 @ example.com', 'Q3.2024 @ example.com', 'B.Sc @ example.ac.uk', 'Sr. @ example.com',
                     'Software Intern@Google\nReact.js work', 'Intern@Google\nB.Sc Computing', 'Intern@Google\nLondon\nB.Tech Computing',
                     'React.js\n@example.com', 'Engineer @ Yahoo.com', 'Scores 07 85 90 78 92', 'Scores: 07 85 90 78 92'):
            self.assertEqual(clinic.remove_identifiers(text), text)

    def test_signs_as_the_font_inter_saves_them(self):
        """A browser's PDF in Inter has private characters for some signs and figures."""
        drawn = str.maketrans({'-': '\ue088', '(': '\ue081', ')': '\ue082', '@': '\ue087', ':': '\ue092', '+': '\ue09d', '\u2013': '\ue089'})
        figures = str.maketrans('0123456789', ''.join(map(chr, range(0xe071, 0xe07b))))
        for text in ('NRIC: 900101-14-5678', '900101-14-5678', 'Phone: 012-345 6789', '+60 12-345 6789', '555-123-4567', '(020) 7946-0958', 'JANE@EXAMPLE.COM',
                     'Passport No: A12345678', 'AZ-104, 2019-2023, 2019 \u2013 2021', 'Salary 45000-60000', 'React.js @ example.com'):
            for signs in (drawn, figures, {**drawn, **figures}):   # what stays keeps its own characters
                self.assertEqual(clinic.remove_identifiers(text.translate(signs)),
                                 clinic.remove_identifiers(text).translate(signs), text)
        for text in ('\uf0b7 Python 3 \uf0b7 SQL', '45000\uf0731200', '2019\uf095'):   # another font's icons
            self.assertEqual(clinic.remove_identifiers(text), text)
        self.assertEqual(clinic.remove_identifiers('2019\uf09507700 900123'), '2019\uf095[removed]')

    def test_a_pdf_in_the_font_inter(self):
        """tests/fixtures/inter-font.pdf: eight made-up lines printed from Chrome
        in Inter 4.1, then the same lines with figures of equal width."""
        text, error = extract_text_from_pdf(os.path.join(os.path.dirname(__file__), 'fixtures', 'inter-font.pdf'))
        self.assertIsNone(error)
        self.assertIn('\ue088', text)
        once = 'NRIC: [removed]\n[removed]\nPhone: [removed]\n[removed]\n[removed]\n[removed]\n[removed]\nAZ-104, 2019-2023'
        left = clinic.remove_identifiers(text).strip()
        self.assertEqual(left.translate({**clinic._FONT_FIGURES, **clinic._FONT_SIGNS}), once + '\n' + once)

    def test_inter_with_no_sign_beside_a_word(self):
        """Nothing else in the CV has to show that the font is Inter."""
        for number in ('900101 \ue088 14 \ue088 5678', '012 \ue088 345 6789', '\ue09d33 6 12 34 56 78'):
            self.assertEqual(clinic.remove_identifiers('Jan 2019 \ue089 Mar 2023\n' + number), 'Jan 2019 \ue089 Mar 2023\n' + clinic.REMOVED)
            self.assertEqual(clinic.remove_identifiers('IC No: ' + number), 'IC No: ' + clinic.REMOVED)

    def test_inter_with_only_some_figures_swapped(self):
        for figures in ('0', '1', '4', '6', '9', '3469', '013469'):   # Inter's options for single figures
            drawn = str.maketrans(figures, ''.join(chr(0xe06b + '013469'.index(figure)) for figure in figures))
            for text in ('07946 031469\n1995 - 2023, 01/2014, 1460', 'NRIC: 900101-14-5678\n1995 - 2023, 01/2014, 1460'):
                self.assertEqual(clinic.remove_identifiers(text.translate(drawn)),
                                 clinic.remove_identifiers(text).translate(drawn), (figures, text))

    def test_icons_that_share_inters_characters(self):
        for icon in map(chr, [*clinic._FONT_FIGURES, *clinic._FONT_SIGNS]):
            for gap in ('', ' '):
                text = '\n'.join(icon + gap + line for line in ('Led a team of 5', 'React', '2019 - 2023', '01/2019 - 03/2021', 'AZ-104', '12500 users'))
                self.assertEqual(clinic.remove_identifiers(text), text, ascii(icon + gap))
                if clinic._FONT_SIGNS.get(ord(icon), ' ') not in '(+@':   # those read as the start of a phone number or email
                    self.assertEqual(clinic.remove_identifiers(icon + gap + '45000-60000'), icon + gap + '45000-60000', ascii(icon + gap))
                for contact in ('07700 900123', 'jane.doe@example.com', '+44 7700 900123'):
                    self.assertNotRegex(clinic.remove_identifiers(icon + gap + contact), '7700|900123|jane|example', ascii(icon + gap))

    def test_a_pdf_with_bullets_from_an_icon_font(self):
        """tests/fixtures/icon-font.pdf: a made-up CV printed from Chrome, with
        bullets and a calendar from Simple Line Icons tight against the words."""
        text, error = extract_text_from_pdf(os.path.join(os.path.dirname(__file__), 'fixtures', 'icon-font.pdf'))
        self.assertIsNone(error)
        for line in ('\ue080React', '\ue0752019 - 2023'):
            self.assertIn(line, text)
        expected = text.replace('jane.doe@example.com', clinic.REMOVED).replace('07700 900123', clinic.REMOVED)
        self.assertEqual(clinic.remove_identifiers(text), expected)
        found = keyword_engine.extract_keywords_from_text(clinic.remove_identifiers(text))
        self.assertEqual(found, keyword_engine.extract_keywords_from_text(expected))

    def test_an_id_card_number_with_invisible_marks(self):
        for mark in ('\xad', '\u200b', '\xad\xad'):
            self.assertEqual(clinic.remove_identifiers(f'900101{mark}14{mark}5678'), clinic.REMOVED, ascii(mark))

    def test_every_skill_before_an_at_sign_kept(self):
        spellings = {alias for aliases in keyword_engine.TERM_ALIASES.values() for alias in aliases if re.fullmatch(r'[\w .+#/&-]+', alias)}
        for skill in keyword_engine.TECHNICAL_SKILLS | keyword_engine.CERTIFICATIONS | spellings | {'Python3', 'HTML5', 'CSS3', 'OAuth2', 'Power BI'}:
            for text in ('Lead, {} @ example.com', '{}\n@example.com', 'Intern@Google\n{} work', 'Intern@Google.\n{} work'):
                for name in (skill, skill.upper(), skill.title()):
                    if name != skill.lower() or '.\n' not in text:   # "jane@example." then "com" looks the same
                        self.assertIn(name, clinic.remove_identifiers(text.format(name)), text)
        for text in ('Software Intern@Google.\nLed a team of 4', 'Intern@Google.\nPower BI dashboards'):
            self.assertEqual(clinic.remove_identifiers(text), text)

    def test_mailboxes_with_capitals_and_a_third_phone(self):
        for text in ('jane (at) Gmail.com', 'JANE (AT) GMAIL.COM', 'jane [at] Outlook [dot] com', 'jane @ Hotmail.com', 'Jane (at) Gmail.com', 'jane [at] Example [dot] com'):
            self.assertEqual(clinic.remove_identifiers(text), clinic.REMOVED, text)
        for text in ('Tel: 9123 4567 / 8123 4567 / 9234 5678', 'Tel: 9123 4567 / 8123 4567 mobile'):
            self.assertNotRegex(clinic.remove_identifiers(text), r'\d', text)

    def test_round_figures_side_by_side_kept(self):
        for text in ('45000-60000', '\u00a345000 - 60000', '12000 15000 18000', 'Salary 45000 60000', 'CVE-2021-44228', 'CVE-2021-44228 CVE-2014-0160'):
            self.assertEqual(clinic.remove_identifiers(text), text, text)

    def test_privacy_page_says_most(self):
        with open(os.path.join(os.path.dirname(clinic.__file__), '..', 'templates', 'privacy.html'), encoding='utf-8') as page:
            self.assertIn('Most email addresses, phone numbers and ID card and passport numbers are taken out', page.read())

    def test_email_broken_twice(self):
        for text in ('jane.sample@\nexample-mail.\ncom', 'jane.sample@exam\nple-mail.\ncom', 'jane.sample@\nlong-\nname.co.uk'):
            self.assertEqual(clinic.remove_identifiers(text + '\nPython'), clinic.REMOVED + '\nPython', text)

    def test_email_broken_anywhere(self):
        """Once or twice, whatever the number of parts, the ending or the capitals."""
        for address in ('j_sample@students.long-university.ac.uk', 'jane@mail.example.com', 'jane.sample@dept.example.co.uk', 'jane@a.b.example.org',
                        'jane@example.technology', 'jane@EXAMPLE.COM', 'JANE.SAMPLE@Mail.Example.Com', 'jane@example.com'):
            local, start = address.split('@')[0], address.index('@')
            for first in range(start, len(address)):
                for second in [None, *range(first + 1, len(address))]:
                    broken = address[:first] + '\n' + (address[first:] if second is None else address[first:second] + '\n' + address[second:])
                    left = clinic.remove_identifiers(f'Python\n{broken}\nSQL')
                    self.assertNotIn(local, left, broken)
                    self.assertNotIn('@', left, broken)
                    self.assertTrue(left.startswith('Python\n[removed]') and left.endswith('\nSQL'), (broken, left))
        for text in ('Engineer@acme.\nPython', 'Engineer@acme\nTeam lead', 'Engineer@acme\nPython\nNode.js', 'Engineer@acme\nnode.js and react', 'Engineer@acme.\nmaintained the site', 'Team@acme.\nThen'):
            self.assertEqual(clinic.remove_identifiers(text), text, text)

        self.assertEqual(clinic.remove_identifiers('jane@acme.\njohn@acme.\ncom\nLondon office\nTel 07700 900123 and more text'),
                         '[removed]\nLondon office\nTel [removed] and more text')

    def test_phone_broken_at_a_space(self):
        for text in ('Tel 07700-\n900123 mobile', 'Tel 07700\n900123 mobile', '+65 9123\n4567 or email', '07700-\n900123 any time'):
            self.assertAllGone(text)
        for number in ('+60 12-345 6789', '+65 9123 4567', '+91 98765 43210', '+44 20 7946 0958', '+44 (0)20 7946 0958', '+1 555 123 4567',
                       '+44 7700 900 123', '+44 7700 900123', '+60123 456 789', '012-345 6789', '020 7946 0958', '07700 900123', '07700 900 123', '(020) 7946 0958'):
            for at in (i for i, sign in enumerate(number) if sign == ' ' and i > 3):
                for layout in ('{}', 'Phone: {}', 'Python\n{}\nSQL', 'Leeds\n{}\njane@example.com', '{}\n2019 - 2023'):
                    text = layout.format(number[:at] + '\n' + number[at + 1:])
                    self.assertAllGone(text, '20192023' if '2023' in text else '')
        for after in ('10 000 000 downloads', '2018 to 2020', '09:00 - 17:00', '12-3-4 Jalan Example', '1920x1080', '45 staff', '100', '1250'):
            for phone in ('012-345 6789', '+65 9123 4567', '07700 900123', '03-1234 5678'):
                self.assertEqual(clinic.remove_identifiers(f'Tel: {phone}\n{after}'), f'Tel: [removed]\n{after}')
        for text in ('+15% 2019\n4500 users', '2019 - 2023\n1250 users', '+20\n1250 calls', '+12 000\n4500 users', '01/2019\n03/2023', '0900 - 1700\n0900 - 1700',
                     'Grew +20 2019\n2019 - 2023', '0.95\n12345', '06.04.10\n81629'):
            self.assertEqual(clinic.remove_identifiers(text), text, text)

    def test_a_second_run_changes_nothing(self):
        """The rewrite cleans text that the scan has already cleaned."""
        for text in ('Passport No A1234567 (expires 2030)\nOrders\n1234567\nend', 'IC No | 900101-14-5678\nRevenue | 1250750', 'IC No:\n900101-14-5678\n1250750',
                     'Tel: +60 12-345\n6789 linkedin.com/in/jane\nNRIC: S1234567D', 'jane@example.\ncom\nPassport: British\n1250750', '[removed]\n1250750'):
            once = clinic.remove_identifiers(text)
            self.assertEqual(clinic.remove_identifiers(once), once, text)

    def test_contact_lines_wrapped_at_every_width(self):
        """Whatever comes after the number on its last line."""
        contact = ('Jane Sample{s}{p}{s}jane@example.com{s}linkedin.com/in/jane', '{p}{s}github.com/jane{s}Leeds',
                   'Tel: {p}{s}email: jane@example.com{s}www.jane.example', '{p}{s}https://jane.example{s}open to work', '{p}{s}2019 - 2023')
        for phone in ('+60 12-345 6789', '+65 9123 4567', '+44 7700 900123', '+44 20 7946 0958', '+91 98765 43210', '012-345 6789', '07700 900123', '+234 803 123 4567'):
            for line in contact:
                for between in (' ', '  ', '   ', '\t', ' | ', ', ', ' \u2022 '):
                    text = line.format(p=phone, s=between)
                    for at in (i for i, sign in enumerate(phone) if sign == ' ' and i > 3):
                        left = clinic.remove_identifiers(text.replace(phone, phone[:at] + '\n' + phone[at + 1:]))
                        # The years go too when only a space parts them, as in the first rules.
                        self.assertIn(re.sub(r'\D', '', left), ('', '20192023') if '2019' in line else ('',), (text, at, left))
        for text in ('+44 7700\n900123 Sales Manager', '07700\n900123 People Partner', 'Phone: 9123 4567 Sales Manager'):
            self.assertAllGone(text)
        for text in ('Certificate 0123456\n2019', '+15 0000\n4500 users', '012345\n1250 students', 'Project 01234\n25000 accounts migrated', 'Ref 0123456\n350 suppliers managed'):
            self.assertEqual(clinic.remove_identifiers(text), text, text)

    def test_names_with_figures_kept_in_a_list_with_a_label(self):
        names = ('ISO27001', 'PRINCE2', 'AZ-104', 'ISO 27001', 'EC2')
        for mark in (' \u2022 ', ' \u00b7 ', ' / ', ' - ', ' \u2013 ', ': ', ', ', '; ', ' | ', '\n', ' '):
            for label in ('Entra ID', 'UK passport', 'British passport', 'Digital IC'):
                for name in names + (('Windows10',) if mark not in (': ', ' ') else ()):
                    for after in ('', ' \u2022 SIEM', ' 2019'):
                        text = f'Okta \u2022 {label}{mark}{name}{after}'
                        self.assertEqual(clinic.remove_identifiers(text), text, text)
        for text in ('Passport No: S3 1234567', 'Passport: S3 123 4567', 'UK passport \u2022 C4VKLFTK9', 'UK passport - A1234567', 'UK passport / 12345678', 'Passport - X1234AB', 'Passport \u2013 c4vklftk9', 'Passport - ABCDE1234F'):
            self.assertAllGone(text)

    def test_a_label_decides_only_for_what_belongs_to_it(self):
        for text in ('British passport holder\nCOMP1010 Programming', 'Full UK passport\n\nWindows10 rollout', 'British passport, ISO27001 lead auditor',
                     'Issued ID, 1250450 cards', 'Support by phone, 1250450 a year', 'Engineer\n@acme.com built it', 'python\n@booking.com',
                     'Exam results 2020: AB 12 34 56 C'):
            self.assertEqual(clinic.remove_identifiers(text), text, text)
        for text in ('Mobile 98100-45600', 'Tel: 98100 45600', '9100-4500-1200', '12500 98456700', '8800 1200 3400', 'Phone\nPassport No\n60123456789\n1234 5678',
                     'Phone\nPassport No\n91234567\n1234 5678', 'Passport No\nABCDE1234F', 'British passport, 12345678', 'British passport, A1234 5678'):
            self.assertAllGone(text)

    def test_removed_in_full(self):
        for text, want in (
                ('DOB 1990-01-02 07700 900123', 'DOB 1990-01-02 [removed]'), ('05-01-2026 020 7946 0958', '05-01-2026 [removed]'),
                ('555 123 4567 555 765 4321 2019 - 2023', '[removed] [removed] 2019 - 2023'),
                ('Passport: British, 1234567 expires 2030', 'Passport: British, [removed] expires 2030'),
                ('Passport No: Nationality:\nBritish\n1234567', 'Passport No: Nationality:\nBritish\n[removed]'),
                ('QQ 12 34 56 C\nQQ 12 34 56 C', '[removed]\n[removed]'), ('07700900456A1234567', '[removed]'),
                ('jane [at] gmail.com', '[removed]'),
                ('Tel: 9123 4567 / 8123 4567', 'Tel: [removed] / [removed]'), ('+65 9123 4567 / 8123 4567', '[removed] / [removed]'),
                ('Tel: 9123 4567 or 8123 4567', 'Tel: [removed] or [removed]'), ('98765 43210, 98765 43211', '[removed], [removed]'),
                ('98765 43210 2019 - 2023', '[removed] 2019 - 2023'), ('912345678 913456789', '[removed] [removed]'),
                ('DOB 01 02 1990 07700 900123', 'DOB 01 02 1990 [removed]'), ('03 2019 07700 900123', '03 2019 [removed]'),
                ('jane.doe@ example.com', '[removed]'), ('jane.doe @ example.com', '[removed]'), ('jane (at) hotmail.co.uk', '[removed]')):
            self.assertEqual(clinic.remove_identifiers(text), want, text)
        for text in ('Passport No: S3 1234567', 'Passport No: EC2-1234567', 'NRIC: S3 12 34 56 7', 'Passport No: AZ-900 1234',
                     'Passport No:\nS3 1234567', 'Tel: 9123 4000', 'Mobile: 91235000', 'Tel: 22 33 44 55', 'Tel: 04/78 12 34 56', 'Tel - 9123 4567',
                     'Tel. no.: 9123 4567', 'Phone (mobile): 9123 4567', 'Handphone: 9123 4567', 'Tel:\n\n9123 4567', 'Contact no: 9123 4567'):
            self.assertAllGone(text)

    def test_skills_beside_contact_details_stay(self):
        terms = sorted(TECHNICAL_SKILLS | CERTIFICATIONS)
        for term in terms + [t.upper() for t in terms]:
            for detail in ('07700 900123', '+44 7700 900123', '07700 900123 07700 900456', '07700\u2013900123', 'jos\u00e9@example.com',
                           'QQ 12 34 56 C'):
                for layout in ('{0} {1}', '{0}, {1}', '{0} | {1} | {0}', '{0}\n{1}\n{0}', '{0} 2023 {1}', '{1} {0}'):
                    text = layout.format(term, detail)
                    left = clinic.remove_identifiers(text)
                    self.assertEqual((left.replace(clinic.REMOVED, '').count(term), clinic.REMOVED in left), (text.count(term), True), (text, left))

    def test_long_text(self):
        n = 50_000
        started = time.process_time()
        for text in ('id' + ' ' * n + 'x', 'passport' + '\n' * n + 'x', 'a' * n, 'passport\n' + 'a1' * n, 'id no ' * n,
                     'passport (' * n, '1 | ' * n, 'passport' + ' |' * n, 'national ' * n, 'passport\n' + '1 ' * n):
            clinic.remove_identifiers(text)
        self.assertLess(time.process_time() - started, 5)   # about 0.5
        started = time.process_time()
        for part in ('0', '07 ', '+1', '0/', '- - 1', '0770\n', 'a@', '\u00e9', 'a(at)', 'a@a.', '1\u200b', '\u200b', 'tel ', 'phone | ', ' | 1',
                     'QQ 12 34 56 ', '2019 - 2023 ', 'A\u2013', '07700 900123 ', 'iso 27001 ', '555-123-4567 '):
            clinic.remove_identifiers('phone' + part * (n // len(part)) + 'x')
        self.assertLess(time.process_time() - started, 5)   # about 0.7

    def test_kept(self):
        for text in ('2019 - 2023', 'Jan 2018 - Dec 2020', '2018-2020 2021', 'ISO 27001:2022',
                     'GPA 3.75', 'Raised 1,200,000', 'Python 3.11', 'AWS', 'team of 12',
                     '01.2019 - 03.2023', '2019.01 - 2023.03', '85.5 90.2 77.1',
                     'IC design 2', 'a 12000000 budget', 'ID 42'):
            self.assertEqual(clinic.remove_identifiers(text), text, text)


class TipsTests(unittest.TestCase):
    def test_tips_from_env(self):
        with patch.dict(os.environ, {'CLINIC_TIPS': 'Two pages\\n+ Clear file name\n\n'}):
            self.assertEqual(clinic.tips(), [{'text': 'Two pages', 'confirmed': False},
                                             {'text': 'Clear file name', 'confirmed': True}])
        with patch.dict(os.environ, {'CLINIC_TIPS': ''}):
            self.assertEqual(clinic.tips(), [])


if __name__ == '__main__':
    unittest.main()
