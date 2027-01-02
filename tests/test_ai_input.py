"""Claude is not sent all of a long CV or job description. Whatever is built
from the part it did read has to say so.

Two checks keep it that way for new code: no file that calls Claude may
shorten text itself, and every function that calls Claude is given long text
and must name each piece that did not reach the prompt.
"""

import ast
import copy
import json
import unittest
from unittest.mock import patch

from test_ai_reply import CV, KEYWORDS, READERS, ROOT, Base, claude_calls, message, strings

from backend import ai_analyzer, ai_budget, cv_builder

LONG = 'Kept weekly stock records for the shop. '
CV_TEXT = LONG * 600 + 'CV-END'
JOB_TEXT = 'You will keep stock records. ' * 400 + 'JOB-END'
# "Your CV" and "The job description" are found by the text missing from the
# prompt. The builder form sends each section on its own.
SAYS = {'CV-END': 'Your CV is long, so the AI', 'CV-MIDDLE': 'Your CV is long, so the AI',
        'JOB-END': 'The job description is long, so the AI', 'EXPERIENCE-END': 'Your experience section is long',
        'EDUCATION-END': 'Your education section is long', 'SKILLS-END': 'Your skills section is long',
        'PROJECTS-END': 'Your projects section is long', 'CERTIFICATIONS-END': 'Your certifications section is long'}
FORM = {**copy.deepcopy(CV), 'target_job_description': JOB_TEXT, 'skills': ['SQL'] * 40 + ['SKILLS-END'],
        'experience': CV['experience'] * 6 + [{**CV['experience'][0], 'title': 'EXPERIENCE-END'}],
        'education': [{'degree': LONG * 20 + 'EDUCATION-END'}], 'projects': [{'name': 'P'}] * 6 + [{'name': 'PROJECTS-END'}],
        'certifications': [{'name': 'C'}] * 6 + [{'name': 'CERTIFICATIONS-END'}]}
# function name: (call it with long text, the ends of the text it was given)
CALLS = {
    'get_ai_suggestions': (lambda: ai_analyzer.get_ai_suggestions(CV_TEXT, JOB_TEXT, KEYWORDS), ['CV-END', 'JOB-END']),
    'generate_clinic_rewrite': (lambda: ai_analyzer.generate_clinic_rewrite(CV_TEXT, JOB_TEXT), ['CV-END', 'JOB-END']),
    'polish_cv_sections': (lambda: cv_builder.polish_cv_sections(FORM), [end for end in SAYS if not end.startswith('CV-')]),
    'extract_and_polish': (lambda: cv_builder.extract_and_polish(LONG * 300 + 'CV-MIDDLE ' + LONG * 300, JOB_TEXT), ['CV-MIDDLE', 'JOB-END']),
    'generate_cover_letter': (lambda: ai_analyzer.generate_cover_letter(CV_TEXT, JOB_TEXT), ['CV-END', 'JOB-END']),
    'enhance_bullet_point': (lambda: ai_analyzer.enhance_bullet_point(CV_TEXT, JOB_TEXT), ['CV-END', 'JOB-END']),
    'generate_resume_summary': (lambda: ai_analyzer.generate_resume_summary(CV_TEXT, JOB_TEXT), ['CV-END', 'JOB-END']),
}
# Functions that shorten something other than the visitor's text on its way to Claude.
MAY_SHORTEN = {
    '_clip_around': 'a reason or tip from our own ranked list, which the report shows in full',
    '_prompt_priorities': 'our own ranked list, which the report shows in full',
    '_clip': "Claude's reply; _clean_rewrite names what was cut",
    '_clean_rewrite': "Claude's reply; it names what was cut",
    '_get_fallback_suggestions': 'rule-based tips, no AI',
    '_smart_truncate_resume': 'used through PromptText.cv_without_middle',
    **dict.fromkeys(('_extract_section_entries', '_parse_edu_entry', '_parse_cert_entry', '_parse_proj_entry'),
                    'entries read from the CV without AI, after the reply'),
    '_partial_note': 'joins the names of parts with commas',
    '_greets': "looks at the first letter of a word in Claude's reply",
    '_without_greeting': "looks at the first letter of Claude's reply",
    # The routes, which hand the text over
    '_client_ip': 'an address, for rate limits',
    'clinic_scan': 'our own ranked list',
    '_device_hash': 'a hash of the device cookie',
    'tips': 'workshop tips written by us',
    **dict.fromkeys(('remove_identifiers', '_masked', '_before', '_after', '_is_spelt_email', '_is_ni', '_is_unanswered', '_answer'),
                    'takes contact details and ID numbers out, as the privacy page says'),
}


def shortened_in(source):
    """Functions that cut the end off something, or use a library to do it."""
    found = set()

    def look(node, function):
        for child in ast.iter_child_nodes(node):
            inside = child.name if function is None and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else function
            name = getattr(child, 'attr', None) or getattr(child, 'id', None)
            if (isinstance(child, ast.Slice) and child.upper is not None) or name in ('shorten', 'islice', 'textwrap', 'wrap', 'slice'):
                found.add(inside)
            look(child, inside)

    look(ast.parse(source), None)
    return found


class LongTextTests(Base):
    def setUp(self):
        super().setUp()
        self.prompts = []
        real = ai_budget.billed_create
        def spy(client, **kwargs):
            self.prompts.append(kwargs['messages'][0]['content'])
            return real(client, **kwargs)
        patcher = patch.object(ai_budget, 'billed_create', spy)
        patcher.start()
        self.addCleanup(patcher.stop)

    def answer(self, name, call, stop_reason=None):
        good = READERS[name][1]
        self.reply = message(good if isinstance(good, str) else json.dumps(good), stop_reason)
        return call()

    def test_every_function_that_calls_claude_is_here(self):
        self.assertEqual(sorted(CALLS), sorted(READERS), 'add the new Claude call to CALLS, with long text')

    def test_nothing_else_shortens_text_for_a_prompt(self):
        checked = 0
        for path in [*ROOT.glob('*.py'), *(ROOT / 'backend').rglob('*.py')]:
            source = path.read_text()
            routes = path in (ROOT / 'app.py', ROOT / 'backend' / 'clinic.py')
            if routes or (path.name != 'ai_budget.py' and claude_calls(source, path.name)[0]):
                checked += 1
                self.assertEqual(shortened_in(source) - set(MAY_SHORTEN), set(),
                                 f'{path.name}: shorten text for Claude with ai_input.PromptText, which says what was left out')
        self.assertEqual(checked, 4)
        for source in ('def new(t): return f"{t[:3000]}"', 'def new(t):\n    n = 9\n    return t[1:n]',
                       'import textwrap\ndef new(t): return textwrap.shorten(t, 9)', 'def new(t): return t[slice(9)]',
                       'def new(t): return ai_input.shorten(t, 9)', 'async def new(t): return t[:-1]'):
            self.assertEqual(shortened_in(source), {'new'}, source)

    def test_every_answer_names_what_claude_was_not_sent(self):
        for name, (call, ends) in CALLS.items():
            result = self.answer(name, call)
            shown = ' '.join(strings(result))
            self.assertNotIn('error', result, name)
            for end in ends:
                self.assertEqual(end not in self.prompts[-1], SAYS[end] in shown, (name, end))
            if name != 'enhance_bullet_point':  # sends all it is given
                self.assertNotIn(ends[0], self.prompts[-1], name)
            shown = ' '.join(strings(self.answer(name, READERS[name][0])))
            self.assertNotIn('is long, so', shown, name)

    def test_claude_is_told_when_text_was_cut_short(self):
        """Otherwise it calls things missing that it was never sent (#192)."""
        off_with_the_builder = {'polish_cv_sections', 'extract_and_polish', 'enhance_bullet_point', 'generate_resume_summary'}
        for name in set(CALLS) - off_with_the_builder:
            self.answer(name, CALLS[name][0])
            for line in ('CV CUT SHORT: ', 'JOB DESCRIPTION CUT SHORT: '):
                self.assertIn(line, self.prompts[-1], name)
            self.answer(name, READERS[name][0])
            self.assertNotIn('CUT SHORT', self.prompts[-1], name)

    def test_the_note_says_how_much_was_read(self):
        text = 'Did a thing. ' * 1000
        scan, letter = ai_analyzer.get_ai_suggestions, ai_analyzer.generate_cover_letter
        for name, limit, what, ask in (
            ('get_ai_suggestions', 6000, 'Your CV', lambda t: scan(t, 'job', KEYWORDS)),
            ('get_ai_suggestions', 3000, 'The job description', lambda t: scan('cv', t, KEYWORDS)),
            ('generate_cover_letter', 6000, 'Your CV', lambda t: letter(t, 'job')),
            ('generate_cover_letter', 3000, 'The job description', lambda t: letter('cv', t)),
        ):
            cut = text[:limit - 25] + ' Ran the last shop. And this part is over the limit.'
            result = self.answer(name, lambda: ask(cut))
            note = result.get('note') or result['partial_note']
            self.assertRegex(note, f'^{what} is long, so the AI only read about the first 9[89]% of it\\.')
            fits = text[:limit - 1] + '.'
            for whole in (fits, fits + ' \n' * 50):  # blank space is no loss
                self.assertNotIn('is long', ' '.join(strings(self.answer(name, lambda: ask(whole)))))

    def test_no_cv_text_in_an_answer_that_is_saved_or_emailed(self):
        """The privacy page says CV text is not saved. The cache keeps an answer for
        an hour, and the report email sends one, so neither may quote the CV."""
        for name, (call, _) in CALLS.items():
            quoted = 'stock records' in ' '.join(strings(self.answer(name, call)))
            self.assertEqual(quoted, name == 'generate_clinic_rewrite', name)
        self.assertTrue(self.cached)
        self.assertNotIn('generate_clinic_rewrite', [entry[0] for entry in self.cached])
        self.assertNotIn('stock records', json.dumps([entry[1] for entry in self.cached]))

    def test_the_note_is_kept_with_a_saved_answer(self):
        for name in ('get_ai_suggestions', 'generate_cover_letter', 'generate_resume_summary'):
            self.cached.clear()
            self.answer(name, CALLS[name][0])
            self.assertIn('is long, so the AI', json.dumps(self.cached[0][1]), name)

    def test_with_a_broken_reply_too(self):
        scan = dict(READERS['get_ai_suggestions'][1])
        del scan['quick_wins']
        self.reply = message(json.dumps(scan))
        note = CALLS['get_ai_suggestions'][0]()['partial_note']
        self.assertIn('did not come through: quick wins. Your CV is long, so the AI', note)
        self.assertNotIn('Everything else in this report is complete', note)
        note = self.answer('generate_cover_letter', CALLS['generate_cover_letter'][0], 'max_tokens')['note']
        self.assertIn('cut short', note)
        self.assertIn('Your CV is long, so the AI', note)
        # With no advice the report is rule-based, so nothing in it comes from part of a CV.
        self.reply = message(json.dumps({'summary': 'From half a CV', 'cover_letter_points': ['From half a CV']}))
        result = CALLS['get_ai_suggestions'][0]()
        self.assertFalse(result['ai_powered'])
        self.assertNotIn('From half a CV', json.dumps(result))

    def test_the_prompts_and_limits_have_not_grown(self):
        for name, size in (('get_ai_suggestions', 6000 + 3000), ('generate_cover_letter', 6000 + 3000),
                           ('generate_clinic_rewrite', 6000 + 3000), ('generate_resume_summary', 4000 + 2000)):
            self.answer(name, CALLS[name][0])
            long_prompt = self.prompts[-1]
            self.answer(name, READERS[name][0])
            # Our own lines about the cut are counted apart from the visitor's text.
            ours = [line for line in long_prompt.split('\n')
                    if line not in self.prompts[-1].split('\n') and 'stock records' not in line]
            self.assertLessEqual(len('\n'.join(ours)), 800, name)
            grown = len(long_prompt) - len(self.prompts[-1]) - len(''.join(ours))
            self.assertLessEqual(grown, size, name)
            self.assertGreater(grown, size * 0.7 - 10, name)


if __name__ == '__main__':
    unittest.main()
