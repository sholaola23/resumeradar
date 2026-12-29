"""The daily AI budget holds: spend stops at the cap, even under load.

These tests run the real budget code against a private, throwaway
redis-server on a Unix socket, with Claude faked. No request leaves the
machine and nothing is billed.

The load test sends hundreds of AI calls at once from many threads, through
every function that calls Claude, with replies of realistic and worst-case
size, some timeouts and some refused requests. The fake keeps its own ledger
of what Anthropic would have billed. The test checks that the ledger stays
at or under AI_DAILY_COST_LIMIT_USD ($5.00, as on Render), and that the
budget's own record is never lower than the ledger.
"""
import os
import random
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import httpx
import redis
from anthropic import APIStatusError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import ai_analyzer, ai_budget, ai_cache, cv_builder  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAP = 5.00


def _start_redis(socket_path):
    server = subprocess.Popen([
        'redis-server', '--port', '0', '--unixsocket', socket_path,
        '--save', '', '--appendonly', 'no',
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    client = redis.Redis(unix_socket_path=socket_path, decode_responses=True)
    for _ in range(200):
        try:
            client.ping()
            return server
        except redis.ConnectionError:
            time.sleep(.02)
    server.kill()
    raise RuntimeError('redis-server did not start')


def _status_error(code):
    request = httpx.Request('POST', 'https://api.anthropic.invalid/v1/messages')
    return APIStatusError('fake', response=httpx.Response(code, request=request), body=None)


class FakeClaude:
    """Stands in for the Anthropic client. Records what each request would
    have cost if billed, using the budget's own price table."""

    def __init__(self, timeout_rate=0.0, overloaded_rate=0.0, server_error_rate=0.0,
                 worst_case=False, seed=7):
        self.lock = threading.Lock()
        self.random = random.Random(seed)
        self.timeout_rate = timeout_rate
        self.overloaded_rate = overloaded_rate
        self.server_error_rate = server_error_rate
        self.worst_case = worst_case
        self.billed = 0.0
        self.sent = 0
        self.in_flight = 0
        self.max_in_flight = 0
        self.messages = self

    def __call__(self, *_args, **_kwargs):
        return self  # used as make_client

    def create(self, model=None, max_tokens=None, messages=None, **_):
        prompt = messages[0]['content']
        with self.lock:
            self.sent += 1
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
            roll = self.random.random()
            # A real token is about 4 characters of English.
            input_tokens = len(prompt) // 4
            output_tokens = max_tokens if self.worst_case else self.random.randint(max_tokens // 4, max_tokens)
        try:
            time.sleep(0.003)  # keep several requests in flight together
            if roll < self.overloaded_rate:
                raise _status_error(529)  # turned away, not billed
            roll -= self.overloaded_rate
            if roll < self.timeout_rate:
                # May have been processed in full before the connection dropped.
                self._bill(model, input_tokens, max_tokens)
                raise TimeoutError('fake timeout')
            roll -= self.timeout_rate
            if roll < self.server_error_rate:
                self._bill(model, input_tokens, max_tokens)
                raise _status_error(500)
            self._bill(model, input_tokens, output_tokens)
            return types.SimpleNamespace(
                content=[types.SimpleNamespace(type='text', text='{"summary": "ok", "strengths": ["ok"]}')],
                usage=types.SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens),
            )
        finally:
            with self.lock:
                self.in_flight -= 1

    def _bill(self, model, input_tokens, output_tokens):
        with self.lock:
            self.billed += ai_budget._estimate_cost(input_tokens, output_tokens, model)


CV = ('Data analyst. Built weekly sales dashboards in Tableau for 40 store managers. '
      'Wrote SQL and Python to automate stock reports. ') * 60
JOB = 'We need a data analyst with SQL, Python, Tableau and stakeholder reporting skills. ' * 30


def _one_call(i):
    """One AI request of a kind chosen by i. Returns True if Claude answered,
    False if the budget refused it, None if the request failed."""
    cv = f'{CV} ({i})'  # unique, so nothing could come from a cache
    kind = i % 4
    if kind == 0:
        result = ai_analyzer.get_ai_suggestions(cv, JOB, {'missing_keywords': {}})
        if result.get('ai_powered'):
            return True
        return False if 'api_error' in result else None
    if kind == 1:
        result = ai_analyzer.generate_cover_letter(cv, JOB)
    elif kind == 2:
        result = ai_analyzer.enhance_bullet_point(f'Built weekly dashboards ({i})', JOB)
    else:
        result = ai_analyzer.generate_resume_summary(cv, JOB)
    if 'error' not in result:
        return True
    return False if result['error'] in ai_budget.REFUSED_MESSAGES else None


class _RedisTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='rr-budget-')
        cls.socket = cls.tmp.name + '/redis.sock'
        cls.server = _start_redis(cls.socket)
        cls.redis = redis.Redis(unix_socket_path=cls.socket, decode_responses=True,
                                max_connections=200)

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate()
        cls.server.wait(timeout=5)
        cls.tmp.cleanup()

    def setUp(self):
        self.redis.flushdb()  # Only our private Unix-socket Redis instance.
        ai_budget.init(self.redis)
        self.addCleanup(ai_budget.init, None)
        ai_budget._down_until = 0.0
        self.addCleanup(setattr, ai_budget, '_down_until', 0.0)
        no_wait = patch.object(ai_budget, '_RETRY_DELAY_SECONDS', 0)
        no_wait.start()
        self.addCleanup(no_wait.stop)
        ai_cache.init(None)
        env = patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'fake-test-key',
                                      'AI_DAILY_COST_LIMIT_USD': f'{CAP:.2f}'})
        env.start()
        self.addCleanup(env.stop)
        # Quiet the per-call "could not be parsed" and error lines.
        devnull = open(os.devnull, 'w')
        self.addCleanup(devnull.close)
        out = patch('sys.stdout', new=devnull)
        out.start()
        self.addCleanup(out.stop)

    def recorded_cost(self):
        return float(self.redis.get(f'{ai_budget._COST_PREFIX}{ai_budget._today_key()}') or 0)

    def in_flight(self):
        return float(self.redis.get(f'{ai_budget._INFLIGHT_PREFIX}{ai_budget._today_key()}') or 0)

    def recorded_calls(self):
        return int(self.redis.get(f'{ai_budget._BUDGET_PREFIX}{ai_budget._today_key()}') or 0)


class LoadTest(_RedisTestCase):
    def _run(self, fake, calls=1500, workers=48):
        with patch.object(ai_analyzer, 'make_client', fake):
            with ThreadPoolExecutor(max_workers=workers) as pool:
                outcomes = list(pool.map(_one_call, range(calls)))
        return outcomes

    def _assert_cap_held(self, fake, outcomes):
        answered = outcomes.count(True)
        refused = outcomes.count(False)
        print(f'\n  load: {len(outcomes)} requests, {fake.sent} reached Claude, '
              f'{answered} answered, {refused} refused by the budget, '
              f'up to {fake.max_in_flight} at once; billed ${fake.billed:.4f}, '
              f'recorded ${self.recorded_cost():.4f}, cap ${CAP:.2f}', file=sys.__stderr__)
        self.assertGreater(refused, 0, 'the load never reached the cap, so it proves nothing')
        self.assertGreaterEqual(fake.max_in_flight, 8, 'requests did not overlap')
        self.assertLessEqual(fake.billed, CAP + 1e-9, 'billed spend went past the daily cap')
        self.assertLessEqual(self.recorded_cost(), CAP + 1e-9)
        self.assertGreaterEqual(self.recorded_cost() + 1e-9, fake.billed,
                                'the budget recorded less than was billed')
        self.assertAlmostEqual(self.in_flight(), 0.0, places=6)
        # Once the cap is reached, the next call is refused before Claude.
        sent = fake.sent
        with patch.object(ai_analyzer, 'make_client', fake):
            self.assertFalse(_one_call(1))
        self.assertEqual(fake.sent, sent)

    def test_realistic_replies_stop_at_the_cap(self):
        fake = FakeClaude()
        self._assert_cap_held(fake, self._run(fake))

    def test_every_reply_at_max_tokens_stops_at_the_cap(self):
        fake = FakeClaude(worst_case=True)
        self._assert_cap_held(fake, self._run(fake))

    def test_timeouts_overloads_and_server_errors_stop_at_the_cap(self):
        fake = FakeClaude(timeout_rate=0.15, overloaded_rate=0.15, server_error_rate=0.05)
        outcomes = self._run(fake)
        self.assertGreater(outcomes.count(None), 0)
        self._assert_cap_held(fake, outcomes)

    def test_builder_calls_are_budgeted_too(self):
        fake = FakeClaude(worst_case=True)
        cv_data = {'personal': {'name': 'Test Person'}, 'summary': CV, 'experience': [],
                   'education': [], 'skills': ['SQL'], 'certifications': [],
                   'target_job_description': JOB}
        with patch.object(cv_builder, 'make_client', fake), \
                ThreadPoolExecutor(max_workers=32) as pool:
            results = list(pool.map(lambda _: cv_builder.polish_cv_sections(cv_data), range(400)))
        refused = sum(1 for r in results if r.get('error') in ai_budget.REFUSED_MESSAGES)
        self.assertGreater(refused, 0)
        self.assertLessEqual(fake.billed, CAP + 1e-9)
        self.assertGreaterEqual(self.recorded_cost() + 1e-9, fake.billed)


class ReservationTest(_RedisTestCase):
    MODEL = 'claude-sonnet-5'

    def _create(self, fake):
        return ai_budget.billed_create(fake, model=self.MODEL, max_tokens=1000,
                                       messages=[{'role': 'user', 'content': 'x' * 4000}])

    def test_a_reply_is_trued_up_to_its_real_tokens(self):
        reply = self._create(FakeClaude(seed=1))
        expected = ai_budget._estimate_cost(reply.usage.input_tokens, reply.usage.output_tokens, self.MODEL)
        self.assertAlmostEqual(self.recorded_cost(), expected, places=9)
        self.assertEqual(self.recorded_calls(), 1)

    def test_a_timeout_keeps_its_full_reservation(self):
        with self.assertRaises(TimeoutError):
            self._create(FakeClaude(timeout_rate=1.0))
        worst = ai_budget._worst_case_cost(self.MODEL, 'x' * 4000, 1000)
        self.assertAlmostEqual(self.recorded_cost(), worst, places=9)

    def test_a_server_error_keeps_its_full_reservation(self):
        with self.assertRaises(APIStatusError):
            self._create(FakeClaude(server_error_rate=1.0))
        self.assertGreater(self.recorded_cost(), 0)

    def test_a_request_turned_away_gives_its_cost_back_and_retries_once(self):
        fake = FakeClaude(overloaded_rate=1.0)
        with self.assertRaises(APIStatusError):
            self._create(fake)
        self.assertEqual(fake.sent, 2)
        self.assertEqual(self.recorded_cost(), 0)
        self.assertEqual(self.recorded_calls(), 2)

    def test_one_overload_then_an_answer(self):
        fake = FakeClaude()
        real_create = fake.create
        calls = []

        def create(**kw):
            calls.append(1)
            if len(calls) == 1:
                raise _status_error(529)
            return real_create(**kw)
        fake.create = create
        self.assertIsNotNone(self._create(fake))
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.recorded_calls(), 2)
        self.assertAlmostEqual(self.in_flight(), 0.0, places=9)

    def test_a_bad_request_is_not_retried(self):
        calls = []

        def create(**_):
            calls.append(1)
            raise _status_error(400)
        fake = types.SimpleNamespace(messages=types.SimpleNamespace(create=create))
        with self.assertRaises(APIStatusError):
            self._create(fake)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.recorded_cost(), 0)

    def test_calls_still_running_do_not_count_as_spent(self):
        # Worst-case reservations of calls in flight block the cap, but must not
        # push scans onto the economy model before money is spent.
        held = [ai_budget.reserve('claude-sonnet-5', 'x' * 20000, 3000) for _ in range(45)]
        self.assertTrue(all(held))
        self.assertGreater(self.recorded_cost(), 0.6 * CAP)
        self.assertEqual(ai_budget.spent_fraction(), 0.0)
        for r in held:
            ai_budget.settle(r, 1000, 200)
        self.assertAlmostEqual(ai_budget.spent_fraction(),
                               45 * ai_budget._estimate_cost(1000, 200, 'claude-sonnet-5') / CAP, places=9)

    def test_a_reply_without_usage_keeps_the_worst_case(self):
        fake = types.SimpleNamespace(messages=types.SimpleNamespace(
            create=lambda **_: types.SimpleNamespace(content=[], usage=None)))
        self._create(fake)
        self.assertAlmostEqual(self.recorded_cost(),
                               ai_budget._worst_case_cost(self.MODEL, 'x' * 4000, 1000), places=9)

    def test_a_refusal_says_the_day_is_spent_only_when_it_is(self):
        def refusal():
            self.assertIsNone(self._create(FakeClaude()))
            return ai_budget.refused_message()

        # Held by calls still running: it clears when they finish.
        held = []
        while (r := ai_budget.reserve(self.MODEL, 'x' * 20000, 3000)) is not None:
            held.append(r)
        while (r := ai_budget.reserve(self.MODEL, 'x' * 4000, 1000)) is not None:
            held.append(r)
        self.assertEqual(refusal(), ai_budget.AI_UNAVAILABLE_MESSAGE)
        # Unless they died and nothing will settle them: a day of "try again" would be wrong.
        self.redis.delete(ai_budget._running_key(ai_budget.PUBLIC, ai_budget._today_key()))
        self.assertEqual(refusal(), ai_budget.BUDGET_EXCEEDED_MESSAGE)
        # The same money, really spent.
        for r in held:
            ai_budget.settle(r, 10_000_000, 0)
        self.assertEqual(refusal(), ai_budget.BUDGET_EXCEEDED_MESSAGE)
        # Redis down is not a spent budget, even straight after one.
        with patch.object(ai_budget, '_redis', None), patch.dict(os.environ, {'REDIS_URL': 'redis://x'}):
            self.assertEqual(refusal(), ai_budget.AI_UNAVAILABLE_MESSAGE)
        # The day's number of calls is a daily limit too.
        self.redis.flushdb()
        with patch.dict(os.environ, {'AI_DAILY_CALL_LIMIT': '1'}):
            self._create(FakeClaude())
            self.assertEqual(refusal(), ai_budget.BUDGET_EXCEEDED_MESSAGE)

    def test_no_ai_tool_names_a_reason_itself(self):
        """Every tool asks the budget why it was refused, new ones too."""
        for module in (ai_analyzer, cv_builder):
            with open(module.__file__, encoding='utf-8') as f:
                self.assertNotRegex(f.read(), r'BUDGET_EXCEEDED_MESSAGE|AI_UNAVAILABLE_MESSAGE|high demand')

    def test_the_call_cap_holds_as_well(self):
        with patch.dict(os.environ, {'AI_DAILY_CALL_LIMIT': '3'}):
            fake = FakeClaude()
            replies = [self._create(fake) for _ in range(5)]
        self.assertEqual(sum(r is not None for r in replies), 3)
        self.assertEqual(fake.sent, 3)

    def test_a_redis_error_refuses_the_call(self):
        broken = redis.Redis(unix_socket_path=self.tmp.name + '/missing.sock',
                             socket_connect_timeout=0.2)
        ai_budget.init(broken)
        fake = FakeClaude()
        self.assertIsNone(self._create(fake))
        self.assertEqual(fake.sent, 0)
        # Later requests are refused at once for a few seconds, not after
        # another connect timeout each.
        start = time.monotonic()
        self.assertIsNone(self._create(fake))
        self.assertEqual(ai_budget.spent_fraction(), 1.0)
        self.assertLess(time.monotonic() - start, 0.1)

    def test_redis_down_at_startup_refuses_then_recovers(self):
        # The client is made while the server is down, as at a bad boot, and
        # works once the server is up, without a restart.
        sock = self.tmp.name + '/late.sock'
        client = redis.Redis(unix_socket_path=sock, decode_responses=True, socket_connect_timeout=0.2)
        ai_budget.init(client)
        fake = FakeClaude()
        self.assertIsNone(self._create(fake))
        ai_budget._down_until = 0.0  # skip the few seconds' back-off
        late = _start_redis(sock)
        try:
            self.assertIsNotNone(self._create(fake))
            self.assertEqual(fake.sent, 1)
        finally:
            late.terminate()
            late.wait(timeout=5)


class NoRedisTest(unittest.TestCase):
    def setUp(self):
        ai_budget.init(None)

    def test_render_without_redis_refuses(self):
        for env in ({'RENDER': 'true'}, {'REDIS_URL': 'redis://127.0.0.1:1/0'}):
            with patch.dict(os.environ, env, clear=True):
                self.assertIsNone(ai_budget.reserve('claude-sonnet-5', 'hi', 10), env)

    def test_local_run_without_redis_lets_calls_through(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNotNone(ai_budget.reserve('claude-sonnet-5', 'hi', 10))

    def test_app_keeps_a_client_when_redis_is_down_at_startup(self):
        # Import the real app with REDIS_URL pointing at nothing, as on a bad
        # boot: the budget must keep a client (and so refuse), not drop to None.
        code = ('import app; from backend import ai_budget, ai_ratelimit; '
                'print(app._redis_client is None, ai_budget._redis is not None, '
                'ai_budget.reserve("claude-sonnet-5", "hi", 10))')
        env = {'PATH': os.environ.get('PATH', ''), 'REDIS_URL': 'redis://127.0.0.1:1/0',
               'PYTHONPATH': REPO}
        out = subprocess.run([sys.executable, '-c', code], cwd=REPO, env=env,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(out.stdout.strip().splitlines()[-1], 'True True None', out.stderr[-2000:])


class SettingsTest(unittest.TestCase):
    def test_cost_cap_falls_back_to_five_dollars(self):
        for value in (None, '', 'abc', 'inf', '-inf', 'nan', '-1'):
            env = {} if value is None else {'AI_DAILY_COST_LIMIT_USD': value}
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(ai_budget._get_cost_limit(), 5.00, value)

    def test_cost_cap_reads_the_env_var(self):
        with patch.dict(os.environ, {'AI_DAILY_COST_LIMIT_USD': '5.00'}):
            self.assertEqual(ai_budget._get_cost_limit(), 5.00)
        with patch.dict(os.environ, {'AI_DAILY_COST_LIMIT_USD': '2.5'}):
            self.assertEqual(ai_budget._get_cost_limit(), 2.5)

    def test_claude_client_does_not_retry(self):
        self.assertEqual(ai_analyzer.make_client('fake-test-key').max_retries, 0)

    def test_every_claude_call_goes_through_the_budget(self):
        for module in (ai_analyzer, cv_builder):
            with open(module.__file__, encoding='utf-8') as f:
                source = f.read()
            self.assertNotIn('messages.create', source, module.__name__)


if __name__ == '__main__':
    unittest.main()
