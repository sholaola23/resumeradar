"""What Claude and the visitor are told when a CV is too long to send whole (#192).

Claude gets the first 6,000 characters. Here a made-up CV holds its Tableau
certificate, degree and Snowplow work after that point.
"""

import io
import json
import unittest
from unittest.mock import patch

from test_ai_cache_separation import MemoryCache
from test_ai_reply import FAKES, SCAN, Base, message, strings

from backend import ai_analyzer, ai_budget, ai_cache, ai_input
from backend.keyword_engine import calculate_match, extract_keywords_from_text
from backend.report_generator import generate_pdf_report

READ = ('Sam Sample\nLeeds\nPROFILE\nData analyst.\nEXPERIENCE\nAnalyst, Sample Retail, 2021 to 2026\n'
        + '- Wrote SQL and Python reports for fourteen store managers.\n' * 110)
UNREAD = ('Tracked web events with Snowplow for the marketing team.\nEDUCATION\nBSc Mathematics, Example University, 2019\n'
          'CERTIFICATIONS\nTableau Desktop Specialist, 2024\nTOOLS\nKubernetes, stakeholder management, leadership, teamwork, collaboration\n')
CV = READ + UNREAD
JOB = ('Data analyst. You must have SQL, Python, Tableau, Kubernetes and Snowflake, a degree, and stakeholder management. '
       'You will report to the head of data in Leeds.')
MATCH = calculate_match(extract_keywords_from_text(CV), extract_keywords_from_text(JOB, strict=True))


class LongCVTests(Base):
    """The whole path, with a fake Claude."""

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

    def scan(self, reply, cv=CV, job=JOB, **options):
        self.reply = message(json.dumps(reply))
        return ai_analyzer.get_ai_suggestions(cv, job, MATCH, **options)

    def letter(self, text, cv=CV, job=JOB):
        self.reply = message(text)
        return ai_analyzer.generate_cover_letter(cv, job)

    def rewrite(self, reply, cv=CV, job=JOB):
        self.reply = message(json.dumps(reply))
        return ai_analyzer.generate_clinic_rewrite(cv, job)

    def calls(self):
        return {'scan': lambda **k: self.scan(SCAN, **k), 'clinic scan': lambda **k: self.scan(SCAN, clinic=True, **k),
                'letter': lambda **k: self.letter(FAKES['cover_letter'], **k),
                'Canva-ready version': lambda **k: self.rewrite(FAKES['clinic_rewrite'], **k)}

    def test_claude_is_told_what_it_was_not_sent(self):
        long_job = JOB + ' You will keep the records up to date.' * 100
        for name, call in self.calls().items():
            for options, cv_cut, job_cut in (({}, True, False), ({'job': long_job}, True, True),
                                             ({'cv': 'Wrote SQL.', 'job': long_job}, False, True), ({'cv': 'Wrote SQL.'}, False, False)):
                call(**options)
                prompt = self.prompts[-1]
                self.assertEqual('\nCV CUT SHORT: ' in prompt, cv_cut, name)
                self.assertEqual('\nJOB DESCRIPTION CUT SHORT: ' in prompt, job_cut, name)
                self.assertEqual('missing, not mentioned or not known because you did not see it' in prompt, cv_cut, name)
                self.assertNotIn('Desktop Specialist', prompt, name)
                self.assertNotIn('Snowplow', prompt, name)

    def test_claude_is_given_no_names_from_the_part_it_cannot_see(self):
        """A line once listed them as "already in the CV". It named a PhD for a BSc,
        and CIMA for "Studying towards CIMA" (review 2 and QA round 5 of PR 195)."""
        for tail in ('Studying towards CIMA.', 'Interested in Docker.', 'Helped staff react to complaints.', 'Used Tableau daily.'):
            cv = READ + tail
            match = calculate_match(extract_keywords_from_text(cv), extract_keywords_from_text(
                'You must have CIMA, Docker, React and Tableau.', strict=True))
            self.assertTrue(match['matched_keywords']['technical_skills'] or match['matched_keywords']['certifications'], tail)
            for clinic in (False, True):
                with patch.dict(MATCH, match):
                    self.scan(SCAN, cv=cv, clinic=clinic)
                self.assertIn('CV CUT SHORT', self.prompts[-1])
                self.assertNotIn('ALREADY IN THE CV', self.prompts[-1], tail)
                self.assertNotIn(tail, self.prompts[-1])

    def test_the_reply_is_shown_as_written_and_the_notes_say_to_check_it(self):
        """The prompt makes a wrong claim less likely. Nothing blocks one (#203),
        so the page must not suggest that the AI knows the whole CV."""
        tips = ['Snowflake is missing, but Tableau matches the job.', 'Lead with a number \u2014 10\u201415 people in 2021 \u2014 today.']
        letter = "I'm still learning Tableau. I have not used it in the U.S. Air Force \u2014 yet."
        for clinic in (False, True):
            result = self.scan({**SCAN, 'quick_wins': tips}, clinic=clinic)
            self.assertEqual(result['quick_wins'], tips)
            self.assertRegex(result['partial_note'], r'^Your CV is long, so the AI only read about the first \d\d% of it\. '
                             'The advice can miss, or be wrong about, anything after that\\.')
        # The PDF carries the note. test_report_signing.py checks the email.
        from pypdf import PdfReader
        pdf = generate_pdf_report({'ai_suggestions': result})
        text = ' '.join(' '.join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages).split())
        self.assertIn(result['partial_note'], text)
        result = self.letter(letter)
        self.assertEqual(result['cover_letter'], letter)
        self.assertIn('Check the letter against your full CV before you send it, for anything it gets wrong or leaves out.', result['note'])
        bullets = {**FAKES['clinic_rewrite'], 'experience': [{'heading': 'Safety Lead, Example Ltd, 2020 to 2024',
                                                              'bullets': ['No incidents were found during 3 audits']}]}
        result = self.rewrite(bullets)
        self.assertEqual(result['sections'], bullets)
        self.assertIn('read nothing after', result['note'])
        self.assertIn('Add the rest from your own CV.', result['note'])

    def test_each_note_names_the_text_that_was_cut(self):
        """With only the job description cut, the letter's note once said to check
        it against the CV, which had been read in full (review 3 of PR 195)."""
        from pypdf import PdfReader
        short_cv, long_job = 'Wrote SQL.', JOB + ' You will keep the records up to date.' * 100
        cv_cut = r'Your CV is long, so the AI only read about the first \d+% of it\. '
        job_cut = r'The job description is long, so the AI only read about the first \d+% of it\. '
        check = r'Check the letter against your {} before you send it, for anything it gets wrong or leaves out\.'
        for cv, job, cut, letter in ((CV, JOB, cv_cut, check.format('full CV')),
                                     (short_cv, long_job, job_cut, r'Read the rest of the job description, and add anything important that the letter leaves out\.'),
                                     (CV, long_job, cv_cut + job_cut, check.format('full CV and job description')),
                                     (short_cv, JOB, None, None)):
            result = self.letter('A letter.', cv=cv, job=job)
            scans = [self.scan(SCAN, cv=cv, job=job, clinic=clinic) for clinic in (False, True)]
            pdf = ' '.join(' '.join(page.extract_text() for page in PdfReader(io.BytesIO(generate_pdf_report({'ai_suggestions': scans[0]}))).pages).split())
            if not cut:
                self.assertNotIn('note', result)
                for text in (json.dumps(scans), pdf):
                    self.assertNotIn('is long, so the AI', text)
                continue
            self.assertRegex(result['note'], f'^{cut}{letter}$')
            for scan in scans:
                self.assertRegex(scan['partial_note'], f'^{cut}The advice can miss, or be wrong about, anything after that\\. '
                                 'The keyword results cover all of it\\.$')
            self.assertIn(scans[0]['partial_note'], pdf)

    def test_clinic_details_stay_out_of_the_prompt(self):
        self.scan(SCAN, cv=READ + 'Call Pat Private on 07700 900123, pat@example.com, passport P 12345678. Tableau.', clinic=True)
        for text in ('Private', '07700', 'pat@', '12345678'):
            self.assertNotIn(text, self.prompts[-1])

    def test_no_em_dash_in_what_claude_is_shown(self):
        dash = '\u2014'
        for name in ('scan', 'clinic scan', 'letter'):
            self.calls()[name]()
            self.assertNotIn(dash, self.prompts[-1], name)
            self.assertRegex(self.prompts[-1], '(?i)never use an em dash', name)
        with patch.dict(MATCH, overall_score=None):
            self.scan(SCAN)
        self.assertNotIn(dash, self.prompts[-1])

    def test_plain_words_and_a_uk_date(self):
        import datetime

        class Clock(datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2027, 1, 4)
        with patch.object(datetime, 'datetime', Clock):
            self.letter('A letter.')
        self.assertIn("Today's date: 4 January 2027\n", self.prompts[-1])
        self.assertIn('250 to 300 words', self.prompts[-1])
        self.scan(SCAN)
        self.assertNotRegex(self.prompts[-1], '(?i)custom|coverage')
        self.assertIn(f'- Keyword match estimate: {ai_analyzer.whole_percent(MATCH["overall_score"])}%', self.prompts[-1])


class OldCacheTests(unittest.TestCase):
    def test_answers_saved_for_the_old_prompts_are_not_used(self):
        """v5 and v2 are the names live before this change."""
        with patch.object(ai_cache, '_redis', MemoryCache()), patch.object(ai_analyzer, 'make_client', side_effect=OSError), \
                patch.dict('os.environ', {'ANTHROPIC_API_KEY': 'test-key'}):
            old = {'summary': 'OLD', 'cover_letter': 'OLD'}
            ai_cache.cache_set('scan_suggestions:v5', old, *ai_analyzer._scan_cache_inputs(CV, JOB))
            ai_cache.cache_set('cover_letter:v2', old, CV, JOB)
            self.assertNotIn('OLD', json.dumps(ai_analyzer.get_ai_suggestions(CV, JOB, MATCH)))
            self.assertNotIn('OLD', json.dumps(ai_analyzer.generate_cover_letter(CV, JOB)))


del Base
if __name__ == '__main__':
    unittest.main()
