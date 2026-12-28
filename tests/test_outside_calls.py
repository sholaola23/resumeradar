"""A route may only say something worked once the service that does it said so.

The newsletter route used to hand the Beehiiv call to a background task and
answer "success" straight away (#159). These tests find every call to an
outside service in the code themselves, so a new one fails here until it has
a check in CHECKED that breaks the service and reads what the visitor is told.
"""
import ast
import json
import os
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_report_signing import CV, JOB, FakeRedis, app_module, browser_round_trip  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [ROOT / 'app.py', *sorted((ROOT / 'backend').glob('*.py'))]

# Where each outside call is made, and the test that breaks the service.
CHECKED = {
    'app.py:_beehiiv_sign_up': 'test_newsletter_says_what_beehiiv_answered',
    'app.py:_send_confirm_email': 'test_report_emails_say_when_resend_fails',
    'app.py:email_report': 'test_report_emails_say_when_resend_fails',
    'backend/ai_budget.py:billed_create': 'test_cover_letter_says_when_claude_fails',
}
# The switched-off CV builder (404) sends and charges through these files and functions.
BUILDER_FILES = {'stripe_utils.py', 'paystack_utils.py', 'bundle_credits.py'}
BUILDER_FUNCTIONS = {'app.py:_send_cv_email', 'app.py:_send_bundle_email'}

HTTP_MODULES = {'requests', 'httpx', 'urllib', 'urllib3', 'aiohttp', 'http', 'smtplib', 'socket'}
BACKGROUND = {'submit', 'Thread', 'Timer', 'Process', 'ThreadPoolExecutor', 'ProcessPoolExecutor',
              'start_new_thread', 'create_task', 'call_on_close', 'after_this_request'}


def called_name(node):
    parts, func = [], node.func
    while isinstance(func, ast.Attribute):
        parts.insert(0, func.attr)
        func = func.value
    return [func.id if isinstance(func, ast.Name) else '', *parts]


def scan(source, name):
    """(functions that call an outside service, background calls) in one file."""
    tree = ast.parse(source)
    http = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            http |= {a.asname or a.name.split('.')[0] for a in node.names if a.name.split('.')[0] in HTTP_MODULES}
        elif isinstance(node, ast.ImportFrom) and (node.module or '').split('.')[0] in HTTP_MODULES:
            http |= {a.asname or a.name for a in node.names if not (node.module or '').startswith('urllib.parse')}
    outside, background = set(), []
    for top in tree.body:
        for node in ast.walk(top):
            if not isinstance(node, ast.Call):
                continue
            path = called_name(node)
            if ((path[0] in http and 'parse' not in path) or path[-2:] == ['Emails', 'send']
                    or path[-2:] in (['messages', 'create'], ['messages', 'stream'])):
                outside.add(f"{name}:{getattr(top, 'name', '<module>')}")
            if path[-1] in BACKGROUND:
                background.append(f'{name}:{node.lineno} {path[-1]}')
    return outside, background


class OutsideCallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # A call that escapes a test's own fake must never reach the real service.
        import requests
        block = patch.object(requests.sessions.Session, 'send', side_effect=ConnectionError('blocked by the test'))
        block.start()
        cls.addClassCleanup(block.stop)

    def setUp(self):
        env = patch.dict(os.environ, {
            'FLASK_SECRET_KEY': 'test-only-secret', 'RESEND_API_KEY': 'test', 'ANTHROPIC_API_KEY': 'test',
            'BEEHIIV_API_KEY': 'test', 'BEEHIIV_PUBLICATION_ID': 'pub_test',
        })
        for patcher in (env, patch.object(app_module.limiter, 'enabled', False),
                        patch.object(app_module, '_redis_client', FakeRedis())):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = app_module.app.test_client()

    def sign_up(self):
        return self.client.post('/api/subscribe', json={'email': 'me@example.com', 'first_name': 'Jo'})

    def assert_says_it_failed(self, response, case):
        body = response.get_json()
        self.assertGreaterEqual(response.status_code, 400, case)
        self.assertTrue(body.get('error'), case)
        self.assertNotIn('success', body, case)

    # --- the code ----------------------------------------------------------

    def test_every_outside_call_has_a_check(self):
        found = set()
        for path in SOURCES:
            if path.name not in BUILDER_FILES:
                found |= scan(path.read_text(encoding='utf-8'), str(path.relative_to(ROOT)))[0]
        self.assertEqual(found - BUILDER_FUNCTIONS, set(CHECKED))
        for test in CHECKED.values():
            self.assertTrue(hasattr(self, test), test)

    def test_nothing_is_left_to_run_after_the_answer(self):
        for path in SOURCES:
            if path.name not in BUILDER_FILES:
                left = scan(path.read_text(encoding='utf-8'), str(path.relative_to(ROOT)))[1]
                self.assertEqual(left, [], 'the visitor is answered before this has worked')

    def test_the_scan_sees_the_old_newsletter_code(self):
        outside, background = scan(
            'def subscribe():\n'
            '    def task():\n'
            '        import requests as http_requests\n'
            '        http_requests.post("https://example.com")\n'
            '    pool.submit(task)\n', 'old.py')
        self.assertEqual(outside, {'old.py:subscribe'})
        self.assertEqual(background, ['old.py:5 submit'])

    # --- the running app, with the service broken ----------------------------

    def test_newsletter_says_what_beehiiv_answered(self):
        def reply(code, body=None):
            def json():
                if body is None:
                    raise ValueError('not JSON')
                return body
            return types.SimpleNamespace(status_code=code, json=json)

        def status(value):
            return {'data': {'status': value}}

        cases = [
            ('on the list', reply(201, status('active')), 200),
            ('already on the list', reply(200, status('active')), 200),
            ('still being checked', reply(201, status('validating')), 200),
            ('waits for a confirm click', reply(201, status('pending')), 200),
            ('invalid address', reply(201, status('invalid')), 400),
            ('still unsubscribed', reply(201, status('inactive')), 400),
            ('a status we do not know', reply(201, status('needs_attention')), 503),
            ('no status', reply(201, {'data': {}}), 503),
            ('not a subscription', reply(200, []), 503),
            ('not JSON', reply(200), 503),
            ('address refused', reply(400), 400),
            ('address refused (422)', reply(422), 400),
            ('key refused', reply(401), 503),
            ('too many requests', reply(429), 503),
            ('broken', reply(500), 503),
            ('no connection', ConnectionError('me@example.com'), 503),
            ('no answer in time', TimeoutError(), 503),
        ]
        accepted = set()
        for case, answer, code in cases:
            with self.subTest(case), patch('requests.post', side_effect=[answer]) as post, \
                    patch.object(app_module.funnel_metrics, 'record') as record, patch('builtins.print') as log:
                response = self.sign_up()
                self.assertEqual(response.status_code, code)
                self.assertEqual(post.call_count, 1)
                self.assertLessEqual(sum(post.call_args.kwargs['timeout']), 6)
                self.assertNotIn('me@example.com', str(log.call_args_list))
                if code == 200:
                    # Nothing here may tell a new address from one already on the list.
                    accepted.add(response.data)
                    record.assert_called_once_with('subscribe_completed')
                else:
                    self.assert_says_it_failed(response, case)
                    record.assert_not_called()
        self.assertEqual([json.loads(body) for body in accepted], [{'success': True}])

    def test_a_slow_beehiiv_holds_only_one_visitor_and_the_next_is_told(self):
        asked, answer = threading.Semaphore(0), threading.Event()

        def slow(*_, **__):
            asked.release()
            answer.wait(10)
            return types.SimpleNamespace(status_code=201, json=lambda: {'data': {'status': 'active'}})

        waiting = []
        with patch('requests.post', side_effect=slow) as post:
            threads = [threading.Thread(target=lambda: waiting.append(
                app_module.app.test_client().post('/api/subscribe', json={'email': 'a@example.com', 'first_name': 'A'}).status_code
            )) for _ in range(1)]
            for thread in threads:
                thread.start()
            try:
                for _ in threads:
                    self.assertTrue(asked.acquire(timeout=5))
                started = time.monotonic()
                self.assert_says_it_failed(self.sign_up(), 'the place is taken')
                self.assertLess(time.monotonic() - started, 2)
                self.assertEqual(post.call_count, 1)
            finally:
                answer.set()
                for thread in threads:
                    thread.join()
            self.assertEqual(waiting, [200])

    def test_people_signing_up_together_all_get_in(self):
        def quick(*_, **__):
            time.sleep(0.1)
            return types.SimpleNamespace(status_code=201, json=lambda: {'data': {'status': 'active'}})

        codes = []
        with patch('requests.post', side_effect=quick):
            threads = [threading.Thread(target=lambda: codes.append(
                app_module.app.test_client().post('/api/subscribe', json={'email': 'a@example.com', 'first_name': 'A'}).status_code
            )) for _ in range(6)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(codes, [200] * 6)

    def test_report_emails_say_when_resend_fails(self):
        with patch.object(app_module, 'get_ai_suggestions', return_value={'summary': 'Looks good.'}):
            scan_data = browser_round_trip(self.client.post(
                '/api/scan', data={'job_description': JOB, 'resume_text': CV}).get_json())
        for confirmed in (False, True):  # the confirm link, then the report itself
            with self.subTest(confirmed=confirmed), patch.object(app_module, '_is_confirmed', return_value=confirmed), \
                    patch('resend.Emails.send', side_effect=ConnectionError) as send:
                response = self.client.post('/api/email-report', json={'email': 'me@example.com', 'scan_data': scan_data})
                self.assertEqual(send.call_count, 1)
                self.assert_says_it_failed(response, confirmed)

    def test_cover_letter_says_when_claude_fails(self):
        from backend import ai_analyzer
        with patch.object(ai_analyzer.ai_budget, 'billed_create', side_effect=ConnectionError) as ask, \
                patch.object(ai_analyzer, 'make_client'):
            response = self.client.post('/api/generate/cover-letter', json={'resume_text': CV, 'job_description': JOB})
        self.assertEqual(ask.call_count, 1)
        self.assert_says_it_failed(response, 'cover letter')


if __name__ == '__main__':
    unittest.main()
