"""One visitor must never be shown an answer written from another visitor's CV.

All visitors share the 1-hour AI cache, so its key is the only thing keeping
their answers apart. These tests run the real functions and the real key code
against an in-memory cache and a fake Claude that answers with the name and
employer it was sent, so a mixed-up answer names the wrong person.
Offline: no keys, no network, no Redis.
"""
import json
import os
import re
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import ai_analyzer, ai_budget, ai_cache, ai_metrics  # noqa: E402

SHARED_CV = "Data analyst. Built dashboards in SQL and Python for operations teams. "
SHARED_JOB = "We need an analyst who knows SQL, Python and stakeholder reporting. "


def text(shared, line, length, line_first):
    """`length` characters that match every other visitor's except for one line."""
    body = (shared * length)[:length - len(line) - 1]
    return f"{line}\n{body}" if line_first else f"{body}\n{line}"


class MemoryCache:
    """The Redis calls ai_cache makes, plus set in case it moves to that."""

    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def setex(self, key, ttl, value):
        self.store[key] = value

    def set(self, key, value, **_):
        self.store[key] = value


class EchoClaude:
    """Answers with the candidate and employer named in the prompt."""

    def __init__(self):
        self.calls = 0
        self.messages = self

    def create(self, messages=None, **_):
        self.calls += 1
        prompt = messages[0]['content']
        answer = ' at '.join(re.search(rf'{label}: (\w+)', prompt).group(1)
                             for label in ('Candidate', 'Employer'))
        if 'Respond with ONLY valid JSON' in prompt:
            reply = dict.fromkeys(ai_analyzer._SCAN_KEYS, [])
            reply['summary'] = answer
            reply['strengths'] = ['Clear layout']  # a reply with no advice is not cached
            answer = json.dumps(reply)
        return types.SimpleNamespace(
            content=[types.SimpleNamespace(type='text', text=answer)],
            usage=types.SimpleNamespace(input_tokens=100, output_tokens=100))


# Every function that stores an answer in the shared cache: how to get its
# answer, then the CV and job lengths to test it with. The lengths are the most
# its prompt reads, so a key built from only part of what Claude saw is caught.
# (The bullet prompt has no limit.) The bullet and summary tools are off with
# the builder, but their code still writes to the same cache.
TOOLS = {
    'scan suggestions': (lambda c, j: ai_analyzer.get_ai_suggestions(c, j, {})['summary'], 6000, 3000),
    'cover letter': (lambda c, j: ai_analyzer.generate_cover_letter(c, j)['cover_letter'], 6000, 3000),
    'bullet': (lambda c, j: ai_analyzer.enhance_bullet_point(c, j)['enhanced'], 6000, 3000),
    'summary': (lambda c, j: ai_analyzer.generate_resume_summary(c, j)['summary'], 4000, 2000),
}


class VisitorSeparationTests(unittest.TestCase):
    def setUp(self):
        self.claude = EchoClaude()
        for patcher in (
            patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'test-key'}, clear=True),
            patch.object(ai_cache, '_redis', MemoryCache()),
            patch.object(ai_budget, '_redis', None),
            patch.object(ai_metrics, '_redis', None),
            patch.object(ai_analyzer, 'make_client', lambda key: self.claude),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def check(self, visits):
        """Each visit gets its own answer, the first time and from the cache.

        The visitors' texts differ in one line, tried last and then first, so a
        key built from only the start or only the end of a text fails.
        """
        for tool, (ask, cv_length, job_length) in TOOLS.items():
            for line_first in (False, True):
                self.claude.calls = 0
                for from_cache in (False, True):
                    for name, employer in visits:
                        with self.subTest(tool=tool, visitor=name, job=employer,
                                          line_first=line_first, from_cache=from_cache):
                            answer = ask(text(SHARED_CV, f'Candidate: {name}', cv_length, line_first),
                                         text(SHARED_JOB, f'Employer: {employer}', job_length, line_first))
                            self.assertEqual(answer, f'{name} at {employer}')
                # One call per visit: the second pass really did come from the cache.
                with self.subTest(tool=tool, line_first=line_first, check='second pass came from the cache'):
                    self.assertEqual(self.claude.calls, len(visits))

    def test_two_visitors_with_the_same_job_get_their_own_answers(self):
        self.check([('Amara', 'Northwind'), ('Bilal', 'Northwind')])

    def test_one_visitor_with_two_jobs_gets_an_answer_for_each(self):
        self.check([('Amara', 'Northwind'), ('Amara', 'Contoso')])


class CacheKeyTests(unittest.TestCase):
    def test_the_tool_and_every_input_change_the_key(self):
        key = ai_cache._make_key
        keys = [key('letter', 'cv one', 'job one'),
                key('summary', 'cv one', 'job one'),
                key('letter', 'cv two', 'job one'),
                key('letter', 'cv one', 'job two'),
                key('letter', 'job one', 'cv one'),
                key('letter', 'أمل', 'job one'),
                key('letter', 'ليلى', 'job one'),
                key('letter', 'cv onej', 'ob one')]  # same letters, split elsewhere
        self.assertEqual(len(set(keys)), len(keys))
        self.assertEqual(keys[0], key('letter', 'cv one', 'job one'))


if __name__ == '__main__':
    unittest.main()
