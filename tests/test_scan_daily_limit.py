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
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    import app as app_module  # noqa: E402

from backend import ai_analyzer, ai_budget, ai_cache, ai_metrics, ai_ratelimit  # noqa: E402
from backend.keyword_engine import analyze_requirements, calculate_match, extract_keywords_from_text  # noqa: E402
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
        # Every reply at its longest, and real keyword results from adverts
        # near the length limit, written as one long sentence.
        terms = ['Kubernetes', 'Terraform', 'Kafka', 'Spark', 'Jenkins', 'Ansible', 'MongoDB', 'Redis', 'Docker', 'Java']
        for joiner in (', ', ' or '):
            with self.subTest(joiner=joiner):
                self.redis.flushall()
                self.claude.sent = 0
                advert = 'You must have ' + joiner.join(terms) + ' and ' + 'work well with teams and ' * 720
                self.assertGreater(len(advert), 17000)
                results = calculate_match(extract_keywords_from_text(CV), extract_keywords_from_text(advert, strict=True))
                results['priority_recommendations'] = analyze_requirements(CV, advert, results)
                self.assertGreaterEqual(len(results['priority_recommendations']), 8)
                for i in range(LIMIT + 5):
                    ai_analyzer.get_ai_suggestions(f'({i}) {CV}', advert, results, visitor=VISITOR)
                self.assertEqual(self.claude.sent, LIMIT)
                self.assertLess(ai_budget.spent_fraction(), ai_analyzer.FREE_ECONOMY_THRESHOLD)

    def test_prompt_items_are_short_and_still_name_the_term(self):
        ordinary = {'keyword': 'kafka', 'display': 'Kafka', 'reason': 'Job description: “Kafka is required.”',
                    'suggestion': 'If you have used Kafka, say so.', 'one_of': []}
        long = {**ordinary, 'reason': 'x ' * 4000 + 'Kafka' + ' y' * 4000,
                'suggestion': 'Kafka ' + 'z ' * 4000, 'one_of': [str(i) for i in range(200)]}
        kept, clipped = ai_analyzer._prompt_priorities([ordinary, long])
        self.assertEqual(kept, ordinary)
        self.assertLessEqual(len(json.dumps(clipped)), 1000)
        self.assertIn('Kafka', clipped['reason'])
        self.assertIn('Kafka', clipped['suggestion'])
        self.assertEqual(len(long['one_of']), 200, 'the report keeps the full item')

    def test_a_later_scan_does_not_extend_the_counter(self):
        import datetime as dt
        real = dt.datetime
        for hour, most in ((1, 23 * 3600), (23, 3600)):
            class Clock(real):
                @classmethod
                def now(cls, tz=None):
                    return real(2026, 12, 6, hour, 0, 0, tzinfo=dt.timezone.utc)
            with patch.object(ai_ratelimit, 'datetime', Clock):
                for tool in ('scan', 'cover_letter'):
                    key = ai_ratelimit.check_and_increment(tool, VISITOR)
                    self.assertTrue(most - 5 <= self.redis.ttl(key) <= most, (tool, self.redis.ttl(key)))
        self.assertEqual(self.redis.get(key), '2')

    def test_giving_a_go_back_as_the_counter_expires_does_not_recreate_it(self):
        real = self.redis

        class ExpiresAfterRead:
            # The counter's own expiry lands just after anything reads it.
            def __getattr__(self, name):
                return getattr(real, name)

            def get(self, key):
                value = real.get(key)
                real.delete(key)
                return value

        for tool in ('scan', 'cover_letter'):
            for name, client in (('after a read', ExpiresAfterRead()), ('before the give-back', real)):
                with self.subTest(tool=tool, expires=name):
                    key = ai_ratelimit.check_and_increment(tool, VISITOR)
                    if client is real:
                        real.delete(key)
                    ai_ratelimit.init(client)
                    ai_ratelimit.release(key)
                    ai_ratelimit.init(real)
                    self.assertNotEqual(real.ttl(key), -1, 'the counter would never expire')

    def test_giving_back_keeps_the_expiry_and_stops_at_zero(self):
        key = ai_ratelimit.check_and_increment('scan', VISITOR)
        for _ in range(3):
            ai_ratelimit.release(key)
        self.assertEqual(self.redis.get(key), '0')
        self.assertTrue(0 < self.redis.ttl(key) <= 86400)

    def test_scans_refused_in_a_burst_do_not_count(self):
        self._set_used(LIMIT - 1)
        # All 20 read the counter before any of them adds to it.
        start = threading.Barrier(20)
        real = self.redis

        class ReadTogether:
            def __getattr__(self, name):
                return getattr(real, name)

            def get(self, key):
                value = real.get(key)
                start.wait(10)
                return value

        ai_ratelimit.init(ReadTogether())
        with ThreadPoolExecutor(20) as pool:
            uses = [u for u in pool.map(lambda _: ai_ratelimit.check_and_increment('scan', VISITOR), range(20)) if u]
        ai_ratelimit.init(real)
        self.assertEqual(len(uses), 1)
        self.assertEqual(self._used(), LIMIT)

    def test_a_repeat_from_the_cache_is_free_even_past_the_limit(self):
        full = {**dict.fromkeys(ai_analyzer._SCAN_KEYS, []), 'summary': 'x', 'strengths': ['x']}
        with patch.object(ai_analyzer.ai_reply, '_reply_text', return_value=json.dumps(full)):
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
