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

from backend import ai_analyzer, ai_budget, ai_cache, clinic  # noqa: E402
from backend.keyword_engine import CERTIFICATIONS, TECHNICAL_SKILLS  # noqa: E402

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
        for after in (',12 High Street', '. 2019 - 2023 Engineer', ' 2019 - 2023 Engineer', ' 45% growth'):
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
                     'IC | 10 | C | 8 | Go | 9', 'NRIC No |\nJane\nML 2444 3874', 'Passport:\nR 5486 10', 'Nationality | ID\nBritish | SC-900 850',
                     'Belfast, NI | 12500 orders', 'ID | Yes\nSC-900 850\n1234567 orders shipped', 'Passport Details:\nML 2557 5/5\nC#', 'ID card:\nML | 1 | 2007 | C++',
                     'ID card:\nQA 2015 C#', 'ID | 2019/2020', 'ID | 2015-16',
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

    def test_long_text(self):
        n = 50_000
        started = time.process_time()
        for text in ('id' + ' ' * n + 'x', 'passport' + '\n' * n + 'x', 'a' * n, 'passport\n' + 'a1' * n, 'id no ' * n,
                     'passport (' * n, '1 | ' * n, 'passport' + ' |' * n, 'national ' * n, 'passport\n' + '1 ' * n):
            clinic.remove_identifiers(text)
        self.assertLess(time.process_time() - started, 5)   # about 0.5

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
