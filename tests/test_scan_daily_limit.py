"""One visitor can only use so much of the day's AI budget on scans.

Sends real requests to /api/scan against a private, throwaway redis-server,
with Claude faked. Past the daily limit a scan still returns the full report,
without the AI advice, and Claude is not called.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    import app as app_module  # noqa: E402

from backend import ai_analyzer, ai_budget, ai_cache, ai_metrics, ai_ratelimit  # noqa: E402
from test_ai_budget import CV, JOB, FakeClaude, _start_redis  # noqa: E402

# A short CV and job keep 50 real scans quick. The spend test uses the long ones.
SHORT_CV, SHORT_JOB = CV[:800], JOB[:400]
LIMIT = ai_ratelimit.DAILY_LIMITS['scan']
CF_EDGES = ['172.69.224.38', '162.158.216.204', '172.68.229.194']
VISITOR = '198.51.100.23'
OTHER = '198.51.100.99'


class ScanDailyLimitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix='rr-scan-limit-')
        cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        sock = os.path.join(cls.dir, 'r.sock')
        cls.server = _start_redis(sock)
        cls.addClassCleanup(cls.server.wait)
        cls.addClassCleanup(cls.server.terminate)
        import redis
        cls.redis = redis.Redis(unix_socket_path=sock, decode_responses=True)
        cls.addClassCleanup(cls.redis.close)

    def setUp(self):
        self.redis.flushall()
        for module in (ai_ratelimit, ai_budget, ai_cache, ai_metrics):
            module.init(self.redis)
            self.addCleanup(module.init, None)
        app_module.limiter.enabled = False  # only the daily limit decides
        self.addCleanup(setattr, app_module.limiter, 'enabled', True)
        self.claude = FakeClaude(worst_case=True)
        for p in (patch.object(ai_analyzer, 'make_client', self.claude),
                  patch.object(ai_budget, '_RETRY_DELAY_SECONDS', 0),
                  patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'fake', 'AI_DAILY_COST_LIMIT_USD': '5.00'})):
            p.start()
            self.addCleanup(p.stop)
        self.client = app_module.app.test_client()

    def _scan(self, i=0, visitor=VISITOR):
        r = self.client.post(
            '/api/scan', data={'resume_text': f'({i}) {SHORT_CV}', 'job_description': SHORT_JOB},
            headers={'CF-Connecting-IP': visitor},
            environ_base={'REMOTE_ADDR': '10.201.0.7', 'HTTP_X_FORWARDED_FOR': CF_EDGES[i % 3]})
        self.assertEqual(r.status_code, 200)
        return r.get_json()

    def _used(self, visitor=VISITOR):
        keys = self.redis.keys(f'resumeradar:ratelimit:scan:{visitor}:*')
        return int(self.redis.get(keys[0])) if keys else 0

    def _set_used(self, count):
        self._scan(9999)
        key, = self.redis.keys(f'resumeradar:ratelimit:scan:{VISITOR}:*')
        self.redis.set(key, count, keepttl=True)

    def test_the_agreed_number(self):
        self.assertEqual(LIMIT, 50)

    def test_past_the_limit_the_scan_is_whole_but_claude_is_not_called(self):
        with_ai = [self._scan(i) for i in range(LIMIT)][-1]
        self.assertTrue(with_ai['ai_suggestions']['ai_powered'])
        self.assertEqual(self.claude.sent, LIMIT)

        over = self._scan(LIMIT)
        self.assertEqual(self.claude.sent, LIMIT, 'Claude was called past the limit')
        self.assertFalse(over['ai_suggestions']['ai_powered'])
        self.assertIn(f'{LIMIT} scans a day', over['ai_suggestions']['limit_note'])
        skip = {'ai_suggestions', 'resume_text', app_module.report_signing.SIGNATURE_FIELD}
        self.assertEqual({k: v for k, v in over.items() if k not in skip},
                         {k: v for k, v in with_ai.items() if k not in skip})
        self.assertTrue(over[app_module.report_signing.SIGNATURE_FIELD])
        self.assertEqual(ai_metrics.get_metrics('scan')['rate_rejects'], 1)

        # Everyone else still gets AI.
        self.assertTrue(self._scan(0, visitor=OTHER)['ai_suggestions']['ai_powered'])

    def test_one_visitor_cannot_move_everyone_to_the_economy_model(self):
        # Every reply at its longest, from a CV and job past the prompt's trim.
        for i in range(LIMIT + 5):
            ai_analyzer.get_ai_suggestions(f'({i}) {CV}', JOB, {'missing_keywords': {}}, visitor=VISITOR)
        self.assertEqual(self.claude.sent, LIMIT)
        self.assertLess(ai_budget.spent_fraction(), ai_analyzer.FREE_ECONOMY_THRESHOLD)

    def test_the_counter_expires_within_a_day(self):
        self._scan()
        key, = self.redis.keys('resumeradar:ratelimit:scan:*')
        self.assertTrue(0 < self.redis.ttl(key) <= 86400)

    def test_a_repeat_from_the_cache_is_free_even_past_the_limit(self):
        full = {k: 'x' for k in ai_analyzer._SCAN_KEYS}
        with patch.object(ai_analyzer, 'first_text', return_value=json.dumps(full)):
            self._set_used(LIMIT)
            for _ in range(3):
                self.assertTrue(self._scan(9999)['ai_suggestions']['ai_powered'])
        self.assertEqual(self._used(), LIMIT)
        self.assertEqual(self.claude.sent, 1)

    def test_a_call_that_was_not_billed_gives_the_go_back(self):
        self.claude.overloaded_rate = 1.0
        self.assertFalse(self._scan()['ai_suggestions']['ai_powered'])
        self.assertEqual(self._used(), 0)
        self.claude.overloaded_rate = 0.0
        with patch.dict(os.environ, {'AI_DAILY_COST_LIMIT_USD': '0'}):
            over_budget = self._scan(1)['ai_suggestions']
        self.assertFalse(over_budget['ai_powered'])
        self.assertNotIn('limit_note', over_budget)
        self.assertEqual(self._used(), 0)

    def test_a_timeout_may_be_billed_so_it_keeps_the_go(self):
        self.claude.timeout_rate = 1.0
        self.assertFalse(self._scan()['ai_suggestions']['ai_powered'])
        self.assertEqual(self._used(), 1)

    def test_clinic_scans_neither_count_nor_stop(self):
        self._set_used(LIMIT)
        result = ai_analyzer.get_ai_suggestions(CV, JOB, {'missing_keywords': {}}, clinic=True, visitor=VISITOR)
        self.assertTrue(result['ai_powered'])
        self.assertEqual(self._used(), LIMIT)


if __name__ == '__main__':
    unittest.main()
