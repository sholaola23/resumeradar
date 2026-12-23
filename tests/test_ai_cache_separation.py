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

# The texts match except for the last line, as two CVs made from one template
# would, so a key built from only the start of a text is caught too.
SHARED_CV = "Data analyst. Built dashboards in SQL and Python for operations teams. " * 20
SHARED_JOB = "We need an analyst who knows SQL, Python and stakeholder reporting. " * 20


def cv(name):
    return f"{SHARED_CV}\nCandidate: {name}"


def job(employer):
    return f"{SHARED_JOB}\nEmployer: {employer}"


class MemoryCache:
    """The two Redis calls ai_cache makes."""

    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def setex(self, key, ttl, value):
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
            answer = json.dumps(reply)
        return types.SimpleNamespace(
            content=[types.SimpleNamespace(type='text', text=answer)],
            usage=types.SimpleNamespace(input_tokens=100, output_tokens=100))


# Every function that stores an answer in the shared cache, and the field that
# holds it. The bullet and summary tools are off with the builder, but their
# code still writes to the same cache.
TOOLS = {
    'scan suggestions': lambda c, j: ai_analyzer.get_ai_suggestions(c, j, {})['summary'],
    'cover letter': lambda c, j: ai_analyzer.generate_cover_letter(c, j)['cover_letter'],
    'bullet': lambda c, j: ai_analyzer.enhance_bullet_point(c, j)['enhanced'],
    'summary': lambda c, j: ai_analyzer.generate_resume_summary(c, j)['summary'],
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

    def check(self, tool, visits):
        """Each visit gets its own answer, the first time and from the cache."""
        self.claude.calls = 0
        for from_cache in (False, True):
            for name, employer in visits:
                with self.subTest(tool=tool, visitor=name, job=employer, from_cache=from_cache):
                    self.assertEqual(TOOLS[tool](cv(name), job(employer)), f'{name} at {employer}')
        # One call per visit: the second pass really did come from the cache.
        with self.subTest(tool=tool, check='second pass came from the cache'):
            self.assertEqual(self.claude.calls, len(visits))

    def test_two_visitors_with_the_same_job_get_their_own_answers(self):
        for tool in TOOLS:
            self.check(tool, [('Amara', 'Northwind'), ('Bilal', 'Northwind')])

    def test_one_visitor_with_two_jobs_gets_an_answer_for_each(self):
        for tool in TOOLS:
            self.check(tool, [('Amara', 'Northwind'), ('Amara', 'Contoso')])


class CacheKeyTests(unittest.TestCase):
    def test_the_tool_and_every_input_change_the_key(self):
        key = ai_cache._make_key
        keys = [key('letter', 'cv one', 'job one'),
                key('summary', 'cv one', 'job one'),
                key('letter', 'cv two', 'job one'),
                key('letter', 'cv one', 'job two'),
                key('letter', 'job one', 'cv one'),
                key('letter', 'cv onej', 'ob one')]  # same letters, split elsewhere
        self.assertEqual(len(set(keys)), len(keys))
        self.assertEqual(keys[0], key('letter', 'cv one', 'job one'))


if __name__ == '__main__':
    unittest.main()
