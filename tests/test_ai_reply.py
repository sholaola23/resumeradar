"""Whatever Claude sends back, the visitor gets a whole report.

Every function that calls Claude is fed broken replies: cut off at every
point, each field in the wrong shape, missing and extra fields, plain text,
nothing at all, and thousands of random mixes. Its answer must always be in
the shape the page, the PDF and the email expect, with no raw JSON in it.
Offline: Claude is a fake, so no AI call is paid for.

Any new code that calls Claude fails test_every_claude_call_is_covered until
it goes through ai_budget.billed_create and its function is in READERS.
"""
import ast
import contextlib
import copy
import io
import json
import os
import random
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pypdf import PdfReader  # noqa: E402

from backend import ai_analyzer, ai_budget, ai_cache, cv_builder  # noqa: E402
from backend.report_generator import generate_pdf_report  # noqa: E402

FAKES = json.loads((ROOT / 'tests/user-check/fixtures.json').read_text())['fake_ai']
SCAN = FAKES['scan']
KEYWORDS = {'overall_score': 60, 'matched_keywords': {'technical_skills': ['sql']},
            'missing_keywords': {'technical_skills': ['tableau']}}
CV = {'personal': {'full_name': 'Sample Person'}, 'summary': 'Own summary', 'skills': ['SQL'],
      'experience': [{'title': 'Analyst', 'company': 'Example Ltd', 'start_date': '2020', 'end_date': '2022',
                      'bullets': ['Own bullet']}],
      'education': [], 'projects': [], 'certifications': [], 'target_job_description': 'job'}
POLISHED = {
    'summary': 'Polished summary', 'skills': ['SQL'],
    'experience': [{'title': 'Analyst', 'company': 'Example Ltd', 'start_date': '2020', 'end_date': '2022',
                    'bullets': ['Polished bullet']}],
    'education': [{'degree': 'BSc', 'institution': 'Example University', 'graduation_date': '2020', 'details': ''}],
    'projects': [{'name': 'P', 'url': '', 'technologies': '', 'description': 'D'}],
    'certifications': [{'name': 'C', 'issuer': '', 'date': ''}],
    'smart_suggestions': ['Add a number'],
}
EXTRACTED = {**POLISHED, 'personal': {'full_name': 'Sample Person', 'email': '', 'phone': '', 'location': '',
                                      'linkedin': ''},
             'skills': {'matched': ['SQL'], 'missing': [], 'additional': ['Excel']}}

# function name: (call it, a good reply)
READERS = {
    'get_ai_suggestions': (lambda: ai_analyzer.get_ai_suggestions('cv', 'job', KEYWORDS), SCAN),
    'generate_clinic_rewrite': (lambda: ai_analyzer.generate_clinic_rewrite('cv', 'job'), FAKES['clinic_rewrite']),
    'polish_cv_sections': (lambda: cv_builder.polish_cv_sections(copy.deepcopy(CV)), POLISHED),
    'extract_and_polish': (lambda: cv_builder.extract_and_polish('cv', 'job'), EXTRACTED),
    'generate_cover_letter': (lambda: ai_analyzer.generate_cover_letter('cv', 'job'), FAKES['cover_letter']),
    'enhance_bullet_point': (lambda: ai_analyzer.enhance_bullet_point('bullet'), FAKES['bullet']),
    'generate_resume_summary': (lambda: ai_analyzer.generate_resume_summary('cv', 'job'), FAKES['summary']),
}
JSON_READERS = {name: reader for name, reader in READERS.items() if isinstance(reader[1], dict)}
WRONG = ['Good with data', '', None, 7, 1.5, True, {}, {'a': 1}, [None], [1], [[]], [{}], ['', None],
         ['fine', {'text': 'odd'}], [{'section': 'X'}], '{"summary": "raw"}', ['```json'], '\ud800', float('nan')]
NOT_JSON = ['', ' ', 'Sorry, I cannot help with that.', '{', '{"', '[', '[]', 'null', '7', '"text"', '{}', '}{', '```json',
            '```json\n```', '[' * 5000, '{"summary": ' + '[' * 5000, '{"summary": "a" "b"}', '{summary: 1}']
RAW = ('```', '{"', '":', '{\'', "': ")
EXTRA = {'api_error': 'x', 'unbilled': True, 'limit_note': 'x', 'partial_note': 'x', 'ai_powered': False,
         'error': 'x', '_from_cache': True, 'unknown': {'a': 1}}


def message(text, stop_reason=None):
    return types.SimpleNamespace(content=[types.SimpleNamespace(type='text', text=text)], stop_reason=stop_reason,
                                 usage=types.SimpleNamespace(input_tokens=1, output_tokens=1))


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, dict)):
        for item in value.values() if isinstance(value, dict) else value:
            yield from strings(item)


def same_shape(value, good, path=''):
    """Differences in type between an answer and a good one."""
    if isinstance(good, list):
        if not isinstance(value, list):
            return [f'{path} is {type(value).__name__}']
        return [e for i, item in enumerate(value) for e in (same_shape(item, good[0], f'{path}[{i}]') if good else [])]
    if isinstance(good, dict):
        if not isinstance(value, dict):
            return [f'{path} is {type(value).__name__}']
        return [e for key in good for e in same_shape(value.get(key), good[key], f'{path}.{key}')]
    return [] if type(value) is type(good) else [f'{path} is {type(value).__name__}']


def claude_calls(source, filename):
    """(functions that mention billed_create, ways of reaching Claude without it).

    Any mention counts, whatever it is imported as, and so does the name in a
    string (getattr). Only billed_create itself may use a client's messages,
    and only make_client may build a client.
    """
    callers, direct = set(), []

    def look(node, function):
        for child in ast.iter_child_nodes(node):
            inside = function
            if function is None and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                inside = child.name
            names = {getattr(child, 'attr', None), getattr(child, 'id', None),
                     child.value if isinstance(child, ast.Constant) and isinstance(child.value, str) else None}
            if isinstance(child, ast.alias):
                names.add(child.name)
            if 'billed_create' in names:
                callers.add(inside or f'{filename} (outside any function)')
            allowed = (filename, inside) == ('ai_budget.py', 'billed_create')
            # .messages and .beta are how the client is called; the rest are other ways in.
            if not allowed and (isinstance(child, ast.Attribute) and child.attr in ('messages', 'beta', 'completions')
                                or any(n and ('api.anthropic.com' in n or 'messages.create' in n) for n in names)):
                direct.append(f'{filename}: {inside}')
            if isinstance(child, (ast.Import, ast.ImportFrom)):
                module = [getattr(child, 'module', None) or ''] + [a.name for a in child.names]
                if any(m.split('.')[0] == 'anthropic' for m in module):
                    imported = (filename, [a.name for a in child.names])
                    if imported not in (('ai_analyzer.py', ['Anthropic']), ('ai_budget.py', ['APIStatusError'])):
                        direct.append(f'{filename}: imports anthropic')
            if 'Anthropic' in names and not isinstance(child, ast.alias) and inside != 'make_client':
                direct.append(f'{filename}: {inside} builds a client')
            look(child, inside)

    look(ast.parse(source), None)
    return callers, direct


class Base(unittest.TestCase):
    def setUp(self):
        self.reply = message('')
        client = types.SimpleNamespace(messages=types.SimpleNamespace(create=lambda **_: self.reply))
        self.log = io.StringIO()
        self.cached = []
        for p in (patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'test-key'}),
                  patch.object(ai_analyzer, 'make_client', lambda _key: client),
                  patch.object(cv_builder, 'make_client', lambda _key: client),
                  patch.object(ai_budget, '_redis_expected', return_value=False),
                  patch.object(ai_budget, 'spent_fraction', return_value=0),
                  patch.object(ai_cache, 'cache_get', return_value=None),
                  patch.object(ai_cache, 'cache_set', side_effect=lambda *a: self.cached.append(a)),
                  contextlib.redirect_stdout(self.log)):
            p.__enter__()
            self.addCleanup(p.__exit__, None, None, None)

    def ask(self, name, reply):
        self.reply = reply if isinstance(reply, types.SimpleNamespace) else message(
            reply if isinstance(reply, str) else json.dumps(reply))
        return READERS[name][0]()

    def check(self, name, result, reply):
        """The promise, for any reply."""
        shown = str(reply)[:300]
        self.assertIsInstance(result, dict, shown)
        for text in strings(result):
            for raw in RAW:
                self.assertNotIn(raw, text, f'{name} shows raw code for {shown}')
        json.dumps(result, allow_nan=False).encode()  # can be sent, signed and stored
        if name == 'get_ai_suggestions':
            self.assertEqual(same_shape(result, SCAN), [], shown)
            self.assertTrue(result['summary'] and result['cover_letter_points'], shown)
            advice = any(result[f] for f in ai_analyzer._ADVICE_LISTS)
            self.assertTrue(advice, shown)
            self.assertIn(result['ai_powered'], (True, False))
            for key in ('unbilled', 'limit_note', 'error'):
                self.assertNotIn(key, result)
        elif 'error' not in result:
            good = READERS[name][1]
            if name == 'generate_clinic_rewrite':
                result = result['sections']
            if isinstance(good, dict):
                self.assertEqual(same_shape(result, good), [], shown)
            else:
                self.assertTrue(any(strings(result)), shown)


class EveryReaderTests(Base):
    def test_every_claude_call_is_covered(self):
        callers, direct = [], []
        for path in [*sorted(ROOT.glob('*.py')), *sorted((ROOT / 'backend').rglob('*.py'))]:
            found, skipping = claude_calls(path.read_text(), path.name)
            callers += found
            direct += skipping
        self.assertEqual(direct, [], 'call Claude through ai_budget.billed_create, or it skips the spend cap')
        # Lists, not sets: a second function with a listed name is still a new one.
        self.assertEqual(sorted(callers), sorted(READERS), 'add the new Claude call to READERS')

    def test_no_way_of_calling_claude_is_missed(self):
        for source in (
            'def new(c): return c.messages.create(model="m")',
            'def new(c):\n    with c.messages.stream(model="m") as s: return s',
            'def new(c):\n    api = c.messages\n    return api.create()',
            'def new(c): return c.beta.messages.create()',
            'async def new(c): return await c.messages.create()',
            'reply = client.messages.create()',
            'import anthropic',
            'def new():\n    from anthropic import Anthropic as A\n    return A()',
            'from backend.ai_analyzer import Anthropic\ndef new(): return Anthropic()',
            'def new(): return requests.post("https://api.anthropic.com/v1/messages")',
        ):
            self.assertTrue(claude_calls(source, 'new.py')[1], source)
        for source in (
            'def new(c): return billed_create(c)',
            'def new(c): return ai_budget.billed_create(c)',
            'async def new(c): return ai_budget.billed_create(c)',
            'from backend.ai_budget import billed_create as ask\ndef new(c): return ask(c)',
            'def new(c):\n    ask = ai_budget.billed_create\n    return ask(c)',
            'def new(c): return getattr(ai_budget, "billed_create")(c)',
            'class New:\n    def ask(self, c): return ai_budget.billed_create(c)',
            'ask = lambda c: ai_budget.billed_create(c)',
        ):
            self.assertTrue(claude_calls(source, 'new.py')[0] - set(READERS), source)

    def test_a_good_reply_is_used_whole(self):
        for name, (_, good) in JSON_READERS.items():
            result = self.ask(name, good)
            self.check(name, result, good)
            for text in strings(good):
                self.assertIn(text, list(strings(result)), name)
            self.assertNotIn('partial_note', result)
            self.assertNotIn('note', result)
        self.assertEqual(self.log.getvalue(), '')

    def test_replies_that_are_not_json(self):
        for name in READERS:
            for reply in NOT_JSON:
                with self.subTest(name=name, reply=reply[:30]):
                    self.check(name, self.ask(name, reply), reply)

    def test_replies_with_no_text(self):
        thinking = types.SimpleNamespace(type='thinking', thinking='x')
        for name in READERS:
            for content in (None, [], [thinking], [types.SimpleNamespace(type='text', text=None)]):
                self.check(name, self.ask(name, types.SimpleNamespace(content=content, usage=None)), content)
            result = self.ask(name, message(json.dumps(READERS[name][1]), 'refusal'))
            self.check(name, result, 'refusal')

    def test_each_field_in_each_wrong_shape(self):
        for name, (_, good) in JSON_READERS.items():
            for field in good:
                for wrong in WRONG:
                    reply = {**good, field: wrong}
                    with self.subTest(name=name, field=field, wrong=repr(wrong)):
                        self.check(name, self.ask(name, reply), reply)
                reply = {k: v for k, v in good.items() if k != field}
                self.check(name, self.ask(name, reply), reply)

    def test_extra_fields_never_get_through(self):
        for name, (_, good) in JSON_READERS.items():
            result = self.ask(name, {**good, **EXTRA})
            self.check(name, result, 'extra fields')
            if name == 'generate_clinic_rewrite':  # it is the visitor's CV, so it says something was left out
                self.assertIn('missing from this version: other sections.', result.pop('note'))
            self.assertEqual(result, self.ask(name, good), name)

    def test_cut_off_at_every_point(self):
        for name, (_, good) in JSON_READERS.items():
            for text in (json.dumps(good, indent=1), '```json\n' + json.dumps(good)):
                for end in range(len(text)):
                    self.check(name, self.ask(name, text[:end]), text[:end])

    def test_thousands_of_random_replies(self):
        rng = random.Random(143)

        def damage(value):
            if rng.random() < 0.15:
                return copy.deepcopy(rng.choice(WRONG))
            if isinstance(value, dict):
                return {k: damage(v) for k, v in value.items() if rng.random() > 0.1}
            if isinstance(value, list):
                return [damage(v) for v in value for _ in range(rng.choice((0, 1, 1, 2)))]
            return value

        for name, (_, good) in JSON_READERS.items():
            for _ in range(1000):
                text = json.dumps(damage(good))
                if rng.random() < 0.5:
                    text = text[:rng.randrange(len(text) + 1)]
                if rng.random() < 0.3 and text:
                    at = rng.randrange(len(text))
                    text = text[:at] + rng.choice('"{}[],:\\ x`\n') + text[at + 1:]
                self.check(name, self.ask(name, text), text)

    def test_code_after_a_sentence_never_shows(self):
        code = ('{"cover_letter": "I am keen."}', "{'letter': 'x'}", '{"a":1} trailing', '[{"a": 1}]', '["a", "b"]',
                '"cover_letter": "I am keen."', '{cover_letter: "x"}', '{"cover_let', '```json', '{', '[]')
        for name in READERS:
            for raw in code:
                for text in ((f'Here is your letter:\n{raw}', f'- {raw}', raw) if raw not in ('{', '[]') else (raw,)):
                    if name not in JSON_READERS:
                        self.assertIn('error', self.ask(name, text), (name, text))
                    else:
                        for field in READERS[name][1]:
                            for wrong in (text, [text]):
                                reply = {**READERS[name][1], field: wrong}
                                self.assertNotIn(text, list(strings(self.ask(name, reply))), (name, field))
        self.assertEqual(self.cached, [])

    def test_real_writing_that_looks_a_bit_like_code_is_kept(self):
        for text in ('{Hiring Manager}, I am keen.', '[Company name] is where I want to work.',
                     'Rename the heading "summary": call it "Profile".', 'I led a team (2020 to 2024): 5 people.',
                     '"Stakeholder management": add it to your Skills section with an example.',
                     '"Make every second count": that line in your advert caught my eye.',
                     'Change "Responsible for": "Led" reads stronger.', 'For "lead": "managed" is clearer.',
                     'I wrote C++ and C# code, and used {braces} in templates.'):
            for name, key in TextToolTests.TOOLS.items():
                self.assertEqual(self.ask(name, text).get(key), text)
            self.assertEqual(self.ask('get_ai_suggestions', {**SCAN, 'strengths': [text]})['strengths'], [text])

    def test_reply_text_never_reaches_the_log(self):
        for name, (_, good) in READERS.items():
            text = json.dumps(good)
            for reply in ('Secret Person at Secret Ltd', text[:len(text) * 2 // 3], '{"summary": "Secret Person'):
                self.ask(name, reply)
        for text in ('Secret', 'Sample', 'Northfield', 'Jordan', 'SQL'):
            self.assertNotIn(text, self.log.getvalue())


class ScanTests(Base):
    def scan(self, reply):
        return self.ask('get_ai_suggestions', reply)

    def test_only_a_whole_reply_is_cached(self):
        self.scan(SCAN)
        self.assertEqual(len(self.cached), 1)
        for field in SCAN:
            for wrong in (7, [None], 'text' if isinstance(SCAN[field], list) else []):
                self.scan({**SCAN, field: wrong})
        text = json.dumps(SCAN)
        for end in range(len(text) - 1):  # without only the last bracket, nothing is missing
            self.scan(text[:end])
        self.assertEqual(len(self.cached), 1)

    def test_empty_lists_are_a_whole_answer(self):
        reply = {**SCAN, 'keyword_suggestions': [], 'rewrite_suggestions': []}
        result = self.scan(reply)
        self.assertNotIn('partial_note', result)
        self.assertEqual(len(self.cached), 1)

    def test_a_reply_with_no_advice_in_it_is_not_an_ai_report(self):
        empty = {**SCAN, **{field: [] for field in ai_analyzer._ADVICE_LISTS}}
        result = self.scan(empty)
        self.check('get_ai_suggestions', result, empty)
        self.assertFalse(result['ai_powered'])
        self.assertEqual(self.cached, [])

    def test_the_clinic_note_names_only_what_that_page_shows(self):
        def note(field):
            self.reply = message(json.dumps({**SCAN, field: 7}))
            return ai_analyzer.get_ai_suggestions('cv', 'job', KEYWORDS, clinic=True).get('partial_note')
        for field in ('strengths', 'keyword_suggestions', 'rewrite_suggestions', 'cover_letter_points'):
            self.assertIsNone(note(field), field)
        self.assertIn('come through: quick wins. ', note('quick_wins'))

    def test_a_bad_field_is_left_out_named_and_the_rest_kept(self):
        for field, name in ai_analyzer._PART_NAMES.items():
            result = self.scan({**SCAN, field: 7})
            self.assertTrue(result['ai_powered'])
            self.assertIn(f'come through: {name}. ', result['partial_note'])
            for other in SCAN:
                if other != field:
                    self.assertEqual(result[other], SCAN[other], (field, other))

    def test_a_rewrite_that_uses_the_other_lists_field_names_is_kept(self):
        """Two of six real scans lost a finished section rewrite (#198)."""
        swaps = {'critical_improvements': {'issue': 'current_issue', 'suggestion': 'suggested_approach'},
                 'rewrite_suggestions': {'current_issue': 'issue', 'suggested_approach': 'suggestion'}}
        for field, names in swaps.items():
            item = SCAN[field][0]
            for swapped in ([a] for a in names), [list(names)]:
                for keys in swapped:
                    odd = {names[k] if k in keys else k: v for k, v in item.items()}
                    before = len(self.cached)
                    result = self.scan({**SCAN, field: [item, odd]})
                    self.assertEqual(result[field], [item, item], (field, keys))
                    self.assertNotIn('partial_note', result)
                    self.assertEqual(len(self.cached), before + 1)
                    self.assertIn(f'{field}.{keys[0]} sent as {names[keys[0]]}', self.log.getvalue())
            # Its own name wins when an entry has both.
            both = {**item, **{other: 'Something else' for other in names.values()}}
            self.assertEqual(self.scan({**SCAN, field: [both]})[field], [item])

    def test_the_log_says_which_field_lost_an_entry_and_why(self):
        item = SCAN['rewrite_suggestions'][0]
        for wrong, why in ((None, 'is absent'), (7, 'is not text'), (' ', 'is empty'), ('{"Secret": "x"}', 'looks like code')):
            self.scan({**SCAN, 'rewrite_suggestions': [item, {**item, 'suggested_approach': wrong, 'Secret': 'Secret'}]})
            self.assertIn(f'rewrite_suggestions.suggested_approach {why}\n', self.log.getvalue())
        self.assertNotIn('Secret', self.log.getvalue())

    def test_the_note_says_some_when_some_of_a_list_is_shown(self):
        for field, name in ai_analyzer._PART_NAMES.items():
            if field == 'summary':
                continue
            note = self.scan({**SCAN, field: [SCAN[field][0], 7]})['partial_note']
            some = 'advice on how to add keywords' if field == 'keyword_suggestions' else name
            self.assertIn(f'did not come through: some of the {some}. ', note)

    def test_a_cut_off_reply_keeps_every_finished_item(self):
        """At every point, whatever Claude finished writing is still shown."""
        text = json.dumps(SCAN)
        for end in range(len(text) - 1):
            result = self.scan(text[:end])
            for field in ('strengths', 'quick_wins', 'cover_letter_points'):
                finished = [s for s in SCAN[field] if json.dumps(s) in text[:end]]
                if finished:
                    self.assertEqual(result[field][:len(finished)], finished, text[:end][-60:])
            if result['ai_powered']:
                self.assertIn('partial_note', result)

    def test_a_missing_comma_loses_nothing_finished_before_it(self):
        text = json.dumps(SCAN)
        for field in ('strengths', 'quick_wins', 'cover_letter_points'):
            first, second = SCAN[field][:2]
            result = self.scan(text.replace(f'{json.dumps(first)}, {json.dumps(second)}',
                                            f'{json.dumps(first)} {json.dumps(second)}'))
            self.assertEqual(result[field][:1], [first])
            self.assertIn('partial_note', result)
        # A stray quote mark is not a missing comma: the half before it is not shown.
        result = self.scan('{"strengths": ["Whole.", "Use the "SQL" word"], "quick_wins": ["x"]}')
        self.assertEqual(result['strengths'], ['Whole.'])
        for odd in ('Use ""CV"" here.', 'Use "CV" here.', 'Use " "CV" here.'):
            result = self.scan(f'{{"strengths": ["Whole.", "{odd}"], "quick_wins": ["x"]}}')
            self.assertEqual(result['strengths'], ['Whole.'], odd)
            result = self.scan(f'{{"strengths": ["Whole."], "summary": "{odd}", "quick_wins": ["x"]}}')
            self.assertNotIn('Use', result['summary'])
            self.assertIn('summary', result['partial_note'])

    def test_the_pdf_says_what_is_missing(self):
        def pdf_text(reply):
            pdf = generate_pdf_report({'match_score': 60, 'ai_suggestions': self.scan(reply)})
            return ' '.join(' '.join(p.extract_text() for p in PdfReader(io.BytesIO(bytes(pdf))).pages).split())
        self.assertIn('did not come through: improvements to start with.',
                      pdf_text({**SCAN, 'quick_wins': 7}))
        self.assertNotIn('did not come through', pdf_text(SCAN))

    def test_no_usable_advice_means_the_rule_based_report(self):
        rule_based = ai_analyzer._get_fallback_suggestions(KEYWORDS)
        for reply in NOT_JSON[:3]:
            result = self.scan(reply)
            self.assertFalse(result['ai_powered'])
            self.assertIn('api_error', result)
            self.assertEqual({k: result[k] for k in rule_based}, rule_based)
        # A finished summary is still used, but nothing claims AI advice.
        result = self.scan('{"summary": "Finished.", "strengths": ["cut o')
        self.assertEqual(result['summary'], 'Finished.')
        self.assertFalse(result['ai_powered'])

    def test_priority_is_always_one_the_page_knows(self):
        item = SCAN['critical_improvements'][0]
        for given, shown in (('HIGH', 'high'), ('urgent', 'medium'), ('', 'medium'), ('low', 'low')):
            result = self.scan({**SCAN, 'critical_improvements': [{**item, 'priority': given}]})
            self.assertEqual(result['critical_improvements'][0]['priority'], shown)

    def test_the_pdf_builds_from_every_broken_reply(self):
        replies = [json.dumps({**SCAN, field: wrong}) for field in SCAN for wrong in WRONG[:14]]
        text = json.dumps(SCAN)
        replies += [text[:end] for end in range(0, len(text), 40)]
        for reply in replies:
            pdf = generate_pdf_report({'match_score': 60, 'ai_suggestions': self.scan(reply)})
            self.assertEqual(bytes(pdf[:4]), b'%PDF', reply[:200])


class TextToolTests(Base):
    TOOLS = {'generate_cover_letter': 'cover_letter', 'enhance_bullet_point': 'enhanced',
             'generate_resume_summary': 'summary'}

    def test_an_unusable_reply_is_an_error_and_is_not_cached(self):
        for name in self.TOOLS:
            for reply in ('', '  \n', '{"text": "x"}', '```json\n{"a": 1}\n```'):
                self.assertIn('error', self.ask(name, reply), (name, reply))
        self.assertEqual(self.cached, [])

    def test_a_code_fence_around_the_text_is_removed(self):
        for name, key in self.TOOLS.items():
            self.assertEqual(self.ask(name, '```\nPlain words here.\n```')[key], 'Plain words here.')

    def test_a_fence_around_the_answer_is_taken_off(self):
        for letter in ('I build weekly dashboards for sales teams.', 'I build weekly dashboards. ' * 40 + 'I would like to talk.'):
            replies = [f'{letter}\n```', f'```\n{letter}', f'```{letter}```', f'```\n```\n{letter}']
            replies += [f'```{label}\n{letter}\n```' for label in ('', 'text', 'plain-text', ' text', '`text')]
            replies += [f'Here is a stronger version of what you asked me to write for you:\n```\n{letter}\n```']
            if len(letter) > 500:  # the length of a real letter: chatter around it is dropped
                replies += [f'{start}\n```\n{letter}\n```\n{end}' for start in ('', 'Here is your cover letter.', '**Cover letter:**')
                            for end in ('', 'Let me know if you want changes.', 'Note: I left out figures the CV does not give. ' * 5)]
            for name, key in self.TOOLS.items():
                for reply in replies:
                    result = self.ask(name, reply)
                    self.assertEqual(result.get(key), letter, (name, reply))
                    self.assertNotIn('note', result)

    def test_no_text_is_lost_at_a_stray_fence(self):
        one, two = 'I build weekly dashboards for sales teams.', 'I would like to do the same for yours.'
        for pieces in ((one, 'Note: 320 words.', ''), (one, two), (one, two, ''), ('', one, two), ('', one, two, ''),
                       ('I bring three things to this role:', '- SQL', two), ('', 'Good morning,', one + ' ' + two)):
            result = self.ask('generate_cover_letter', '\n```\n'.join(pieces))
            self.assertEqual(result['cover_letter'], '\n\n'.join(filter(None, pieces)))
        long = ' '.join([one] * 20)
        self.assertEqual(self.ask('generate_cover_letter', f'{two}\n```\n{long}')['cover_letter'], f'{two}\n\n{long}')
        self.assertIn('Python', self.ask('generate_cover_letter', f'I know SQL and ``` Python\nand more. {two}')['cover_letter'])
        cut = self.ask('generate_cover_letter', message(f'{one} I also bring the following:', 'max_tokens'))
        self.assertEqual(cut['cover_letter'], one)
        self.assertIn('error', self.ask('generate_cover_letter', 'Here is your letter:'))

    def test_only_the_greeting_and_sign_off_are_taken_out_of_a_letter(self):
        one, two = 'I cut monthly reporting from five days to one.', 'Yours is a team I have followed for years.'
        for reply, shown in (
            (f'Dear Hiring Manager, {one}\n\n{two}', f'{one}\n\n{two}'),
            (f'Dear Hiring Manager,\n\n{one}\n\n{two}\n\nYours sincerely,', f'{one}\n\n{two}'),
            (f'Dear Sir or Madam\n{one}\nSincerely, Jordan Example', one),
            (f'# Cover letter\n\nDEAR TEAM: {one}\nBest regards', one),
            (f'{one}\n\n{two}\nYours', f'{one}\n\n{two}'),
            (f'## {one} {two}', f'{one} {two}'),
            ('# I write the newsletter at Acme.', 'I write the newsletter at Acme.'),
            (f'Dear Dr. Okafor \u2013 {one}', one),
            (f'Dear Hiring Manager - {one}', one),
            (f'27 December 2026\n\nDear Hiring Manager,\n\n{one}', f'27 December 2026\n\n{one}'),
            (f'# Cover Letter: Acme Inc.\n\n**Dear Hiring Manager,**\n\n{one}', one),
            ('Dear Hiring Manager, I cut monthly reporting from five\ndays to one.', 'I cut monthly reporting from five\ndays to one.'),
            *((f'{line}\n\n{one}', one) for line in (
                'Dear J. Smith,', 'Dear Acme, Inc. Hiring Team,', 'Dear Amazon.com Hiring Team,', "Dear St. Mary's Recruitment Team,",
                'Dear [Hiring Manager],', 'Dear Hiring Manager at Acme Widgets Ltd,', 'Dear Team!')),
            *((f'{one}\n\n{line}', one) for line in (
                'Sincerely, \u00c9lodie Martin', 'Best regards, \u015eola Ade', 'Sincerely, [your name]', 'Yours respectfully,',
                'Yours sincerely, Jordan Example, MBA', 'Best regards \u2013 Jordan')),
            ('Dear Hiring Manager, London, Leeds,\nand York are where I worked.', 'London, Leeds,\nand York are where I worked.'),
            ('Dear Hiring Manager\u2014I cut costs, Python in hand.', 'I cut costs, Python in hand.'),
            ('Dear Hiring Manager, As a team lead,\nI cut costs.', 'As a team lead,\nI cut costs.'),
            *((line, line) for line in (
                'Dear Hiring Manager. I have led teams in London, Manchester and Leeds.',
                'Dear Hiring Manager I led teams in London, Manchester and Leeds.',
                'Dear customers of Acme, Tesco and Boots taught me patience.',
                'Dear customers write to me often,\nand I answer every one of them.',
                'Dear customers write to me often, and I answer every one of them.')),
            (f'{one}\nDear to me is the idea that data should help people, not confuse them.',) * 2,
            ('Dear to me is the idea that data should help people, not confuse them.',) * 2,
            (f'{one}\nSincerely, I believe this role fits.\nBest regards from a happy customer led me here.',) * 2,
        ):
            self.assertEqual(self.ask('generate_cover_letter', reply), {'cover_letter': shown})
        self.assertIn('error', self.ask('generate_cover_letter', 'Dear Hiring Manager,\n\nYours sincerely,'))

    def test_a_sentence_after_any_greeting_is_kept_whole(self):
        greetings = ('Dear Hiring Manager,', 'Dear Sir or Madam,', 'Dear Dr. Okafor,', 'Dear Acme, Inc. Hiring Team,', 'Dear team:',
                     'DEAR TEAM!', 'Dear Hiring Manager -', 'Dear Hiring Manager.', 'Dear Hiring Manager', '**Dear Hiring Manager,**',
                     'Dear [Name],', 'Dear all \u2013', 'Dear Hiring Manager\u2014', 'Dear Ms. Okafor,', 'Dear Ms. Okafor', 'Dear Acme Ltd.')
        sentences = ('I cut costs.', 'As a team lead,\nI cut costs.', 'Leading a team:\n- I hired four.', 'Python, SQL and people,\nin that order.',
                     'London, Leeds and York,\nfor years.', 'SQL is my trade: I use it daily.', 'Team lead, manager,\nand mentor.',
                     'I am the lead for Acme Inc. and Boots,\nLeeds.', 'Yours is a team I admire.', 'Sincerely, I believe this fits.',
                     'Best regards from customers led me here.', 'Hiring managers, recruiters and teams,\nall trust me.',
                     '2,000 people, one team,\nand me.', 'Data teams\nneed care.', 'MS Excel, SQL and Python are my tools.',
                     "St. Mary's Hospital, London, is where I trained.", 'Dr. Patel, Head of Surgery, taught me.',
                     'Prof. Lee\ntaught me to test.', '3 teams, 2 offices and one goal.')
        for greeting in greetings:
            for gap in (' ', '\n', '\n\n') + (('',) if not greeting[-1].isalpha() else ()):
                if greeting + gap in ('Dear Ms. Okafor ', 'Dear Acme Ltd. '):
                    continue  # no telling where the name ends: "Dear Ms. Okafor London, Leeds"
                for sentence in sentences:
                    shown = ai_analyzer._letter_body(f'{greeting}{gap}{sentence}\n\nThe end.')
                    self.assertIn(f'{sentence}\n\nThe end.', shown, (greeting, gap))
                    if '\n' in gap and greeting[-1] != '.':
                        self.assertEqual(shown, f'{sentence}\n\nThe end.', greeting)

    def test_a_cut_off_cover_letter_ends_on_a_sentence_and_says_so(self):
        result = self.ask('generate_cover_letter', message('First point made. Second point was ab', 'max_tokens'))
        self.assertEqual(result['cover_letter'], 'First point made.')
        self.assertIn('cut short', result['note'])
        self.assertIn('error', self.ask('generate_cover_letter', message('No sentence ends', 'max_tokens')))
        self.assertEqual(self.cached, [])


class PaidUnusableReplyTests(Base):
    def test_it_keeps_the_daily_go(self):
        """A job description that provokes unusable replies can't get past the limit."""
        import app as app_module
        for name in TextToolTests.TOOLS:
            with patch.object(app_module.ai_ratelimit, 'release') as release, app_module.app.app_context():
                response, status = app_module._ai_tool_response(self.ask(name, '{"letter": "x"}'), use='go')
                self.assertEqual(status, 500)
                self.assertEqual(list(response.get_json()), ['error'])
                release.assert_not_called()
                app_module._ai_tool_response({'error': 'Claude is down'}, use='go')
                release.assert_called_once_with('go')

    def test_a_letter_saved_before_the_release_is_not_shown(self):
        """Letters saved under the old name were never checked (#143)."""
        old = {'cover_letter': '{"cover_letter": "I am'}
        with patch.object(ai_cache, 'cache_get', side_effect=lambda tool, *_: old if tool == 'cover_letter' else None):
            result = self.ask('generate_cover_letter', FAKES['cover_letter'])
        self.assertNotIn(old['cover_letter'], result['cover_letter'])
        self.assertEqual(self.cached[-1][0], ai_analyzer.LETTER_CACHE_TOOL)

    def test_a_failed_call_counts_as_it_does_for_a_scan(self):
        """A timeout may still be billed, so it keeps the go. A call Claude turned away gives it back."""
        import app as app_module
        import httpx
        from anthropic import APIStatusError, APITimeoutError
        request = httpx.Request('POST', 'https://example.com')
        refused = APIStatusError('no', response=httpx.Response(400, request=request), body=None)
        for name in TextToolTests.TOOLS:
            for error, given_back in ((APITimeoutError(request), 0), (ConnectionError(), 0), (refused, 1)):
                with patch.object(app_module.ai_ratelimit, 'release') as release, app_module.app.app_context(), \
                        patch.object(ai_budget, 'billed_create', side_effect=error):
                    response, status = app_module._ai_tool_response(self.ask(name, ''), use='go')
                self.assertEqual((status, list(response.get_json())), (500, ['error']))
                self.assertEqual(release.call_count, given_back, (name, error))


class RewriteTests(Base):
    def test_clinic_names_the_missing_sections(self):
        good = FAKES['clinic_rewrite']
        result = self.ask('generate_clinic_rewrite', {**good, 'education': 7})
        self.assertIn('missing from this version: education.', result['note'])
        self.assertEqual(result['sections']['experience'], good['experience'])
        text = json.dumps(good)
        cut = self.ask('generate_clinic_rewrite', text[:text.index('Wrote SQL')])
        self.assertEqual(cut['sections']['summary'], good['summary'])
        self.assertIn('experience, education', cut['note'])

    def test_clinic_never_leaves_part_of_a_cv_out_in_silence(self):
        good = FAKES['clinic_rewrite']
        role = good['experience'][0]
        for section, more in (('experience', [{**role, 'bullets': ['Did it.'] * 9}]),
                              ('experience', [{**role, 'bullets': ['x' * 500]}]), ('education', ['BSc'] * 9),
                              ('skills', ['SQL'] * 20), ('summary', 'x' * 1300)):
            note = self.ask('generate_clinic_rewrite', {**good, section: more}).get('note', '')
            self.assertIn(f'missing from this version: {section}. Add it from your own CV.', note)
        for lost in ({'title': 'Analyst', 'company': 'Example Ltd', 'bullets': ['Did it.']}, {**role, 'heading': None},
                     {**role, 'heading': ''}, {'heading': 'PHP developer', 'company': 'HP', 'bullets': ['Did it.']}, {'heading': 'Analyst', 'company': 'Example Ltd', 'dates': '2020', 'bullets': ['Did it.']}):
            for jobs in ([lost], [role, lost]):
                note = self.ask('generate_clinic_rewrite', {**good, 'experience': jobs}).get('note', '')
                self.assertIn('missing from this version: experience. Add it from your own CV, or try again.', note)
        text = json.dumps({**good, 'projects': [{'name': 'Built a dashboard.'}]})
        for more in ({**good, 'projects': ['Built a dashboard.']}, {**good, 'languages': {'French': True}}, text[:text.index(' dashboard.')]):
            self.assertIn('missing from this version: other sections. Add it', self.ask('generate_clinic_rewrite', more)['note'])
        start = text.index(', "projects"')
        for extra in (', "certifications": "PRINCE2, 2020"}', ' "certifications": "PRINCE2, 2020"}'):
            reply = text[:start] + extra
            for end in range(start + 4, len(reply)):
                self.assertIn('other sections', self.ask('generate_clinic_rewrite', reply[:end]).get('note', ''), reply[start:end])
        for end in ('', ',', '\n', ',}\n\nI left out your contact details as asked.', '\n\nI left out your contact details.'):
            self.assertNotIn('note', self.ask('generate_clinic_rewrite', text[:start] + end))
        for whole in ({'experience': [{'heading': '', 'bullets': []}]}, {'experience': [{**role, 'company': '', 'dates': None}]}, {'projects': []},
                      {'projects': [{'name': '', 'bullets': []}]}, {'languages': [' ', None]},
                      {'experience': [{**role, 'tags': [''], 'current': False}]}):
            self.assertNotIn('note', self.ask('generate_clinic_rewrite', {**good, **whole}))
        # The scan shows all its advice whatever else came, so an extra field is no loss.
        self.assertNotIn('partial_note', self.ask('get_ai_suggestions', {**SCAN, 'extra': 'x'}))
        jobs = [{**role, 'heading': f'Job {n}'} for n in range(1, 11)]
        result = self.ask('generate_clinic_rewrite', {**good, 'experience': jobs})
        self.assertEqual(len(result['sections']['experience']), 8)
        self.assertEqual(result['note'], 'There was no room for: Job 9; Job 10. Add this from your own CV.')
        self.assertNotIn('note', self.ask('generate_clinic_rewrite', {**good, 'experience': jobs[:8]}))
        self.reply = message(json.dumps(good))
        cv = 'Line of a CV.\n' * 420 + 'Led the last team that fits.\n'
        fits = cv + 'x' * (ai_analyzer._REWRITE_CV_CHARS - len(cv))
        self.assertNotIn('note', ai_analyzer.generate_clinic_rewrite(fits, 'job'))
        note = ai_analyzer.generate_clinic_rewrite(fits + 'x', 'job')['note']
        self.assertIn('the AI read nothing after \u201ca CV. Led the last team that fits\u201d. Add the rest from your own CV.', note)

    def test_builder_keeps_the_persons_own_words_for_a_broken_section(self):
        for wrong in ([], [None], 'text', None):
            result = self.ask('polish_cv_sections', {**POLISHED, 'experience': wrong})
            self.assertEqual(result['experience'], CV['experience'])
            self.assertEqual(result['summary'], 'Polished summary')


if __name__ == '__main__':
    unittest.main()
