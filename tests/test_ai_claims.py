"""Nothing says a job seeker lacks something that is in the part of a long CV
Claude was not sent (#192).

Claude gets the first 6,000 characters. Here a made-up CV holds its Tableau
certificate, degree and Snowplow work after that point, and fake replies say
those are missing, as a real one did on 28 December 2026.
"""

import copy
import json
import re
import unittest
from unittest.mock import patch

from test_ai_cache_separation import MemoryCache
from test_ai_reply import FAKES, SCAN, Base, message, strings

from backend import ai_analyzer, ai_budget, ai_cache, ai_claims, ai_input
from backend.keyword_engine import _VOCABULARY, CVTerms, calculate_match, extract_keywords_from_text

READ = ('Sam Sample\nLeeds\nPROFILE\nData analyst.\nEXPERIENCE\nAnalyst, Sample Retail, 2021 to 2026\n'
        + '- Wrote SQL and Python reports for fourteen store managers.\n' * 110)
UNREAD = ('Tracked web events with Snowplow for the marketing team.\nEDUCATION\nBSc Mathematics, Example University, 2019\n'
          'CERTIFICATIONS\nTableau Desktop Specialist, 2024\nTOOLS\nK8s, stakeholder management, leadership, teamwork, collaboration\n')
CV = READ + UNREAD
JOB = ('Data analyst. You must have SQL, Python, Tableau, Kubernetes and Snowflake, a degree, and stakeholder management. '
       'You will report to the head of data in Leeds.')
MATCH = calculate_match(extract_keywords_from_text(CV), extract_keywords_from_text(JOB, strict=True))
LIVE_LETTER = (
    "Agreeing a single sales definition with finance took three meetings. I've presented to groups of up to 80 people, "
    "trained 25 colleagues on reading dashboards, and make a habit of tracing a disputed number back to its source. "
    "I don't know Tableau or Snowflake yet, but I pick up tools quickly \u2014 my SQL, Python and Power BI work has "
    "consistently meant learning new systems and conventions fast.\n\n"
    "I'd welcome the chance to talk. I'm based in Leeds.")

UNTRUE_ADVICE = (
    'Tableau is not mentioned in the CV.', 'There\u2019s no evidence of Tableau.', 'Tableau isn\u2019t shown anywhere.',
    'Add Tableau to your Skills section.', 'If you have used Tableau, say so.', 'You lack Kubernetes experience.',
    'No education section is listed.', 'Your degree is not stated.',
    'Snowplow is absent.', 'Strong SQL, but no Tableau or Snowflake.', 'Learn Tableau before you apply.',
    'Certifications: none listed.', 'I cannot see any Tableau experience.', 'There is little evidence of Tableau.',
    'The CV fails to show Tableau.', 'Mention Tableau in your profile.', 'A Bachelor\u2019s is not mentioned.',
    'No Example University course is shown.',
    # From QA of PR 195.
    'No Snowplow experience is shown.', 'The job needs Tableau, which the CV leaves out.',
    'The job asks for Tableau but the CV only covers Power BI.', 'Your background is in Power BI rather than Tableau.',
    'Consider getting a Tableau certification.', 'You would benefit from gaining Tableau experience.')
TRUE_ADVICE = (
    'Snowflake is not mentioned in the CV.', 'Add Snowflake if you have used it.', 'Add a number to your store reports bullet.',
    'SQL is not mentioned in your profile.', 'Your profile lacks a clear target role.', 'Strong SQL and Python work.',
    'Include how many reports you wrote.', 'Move your Tableau certificate nearer the top.',
    'Add Snowflake to your Skills section.', 'Your Projects are not dated.',
    # Nothing here says the CV lacks what is in the unread part. The first two are from QA of PR 195.
    'Include one example of leadership with a measurable result.',
    "Mention your experience aligning finance on a single definition of 'a sale', which shows the stakeholder collaboration this role needs.",
    'Your bullets show teamwork but not the result; add an outcome.', 'Highlight your Tableau certificate near the top.',
    'Mention your degree in your profile if the job asks for one.', 'Your Tableau bullet has no number.',
    'Include the time saved by your stock checks to a more exact degree.', 'No numbers back up the Tableau work.',
    'Do not repeat Tableau in every bullet.', "Don't repeat Tableau in every bullet.", 'There is no need to repeat Tableau.')
# What the check leaves alone on purpose: soft skills, years and general experience.
NOT_COVERED = (
    'The CV is missing stakeholder management.', 'The CV shows only seven years of experience, and the job asks for ten.',
    'There is no evidence that you have managed people.')
DENIALS = (
    "I don't know Tableau or Snowflake yet.", 'I do not have direct experience of Tableau.', "I haven\u2019t used Tableau.",
    'I have not yet worked with Kubernetes.', "I've never used Snowplow.", 'I have yet to use Tableau.',
    "I'm not certified in Tableau.", 'I am new to Tableau.', 'I lack Tableau experience.', "Tableau is new to me.",
    'While I have no commercial Tableau experience, I learn fast.', "I'm still learning Tableau.",
    "My CV doesn't mention Tableau.", 'Tableau is not a tool I use every day.', 'Although I have limited knowledge of Kubernetes, I am keen.',
    'My experience with Tableau is limited.', 'I cannot claim Tableau experience.', 'I have only basic Tableau skills.',
    "Tableau isn't yet part of my toolkit.",
    # From QA of PR 195.
    'My background is in Power BI rather than Tableau.', 'I would need to get up to speed on Tableau.', 'I do not have a degree.', 'I have not been certified in Tableau.', 'I have not formally studied mathematics.')
NOT_DENIALS = (
    'I have never missed a deadline.', "I don't just build dashboards, I get them used.", 'I have no doubt I can help.',
    'I trained 25 colleagues with no SQL background.', 'I cut reporting time without losing accuracy.',
    "I don't have to be asked twice.", 'I found 4,000 records that were not in the source.',
    "I'd add real value to your team in Leeds.", 'I know SQL and Python well.', 'Nothing slips through my checks.',
    'I have never worked on a project that missed its deadline.', 'I have never used an excuse.', "I don't know everyone in the trade yet.",
    'I have not worked in isolation: I led a team of 12 and cut costs by 30%.',
    'As your next Operations Manager, I would cut waste without cutting service.',
    'I bring stakeholder management without the drama.',
    # True, and nothing in the unread part says otherwise.
    "I don't know Snowflake yet.",
    # From QA of PR 195: the skill is only named, or someone else lacks it.
    'I cut the backlog by 40% without adding staff, using Kubernetes planning.', 'My team had no Tableau training, so I ran weekly sessions.',
    'I trained colleagues who had not used Tableau.', "I don't just use Tableau, I teach it.",
    'I do not rely on Tableau alone.', 'I have no trouble moving between Tableau and SQL.', "I'm not new to Tableau.",
    'My background is not only in Tableau but in SQL.')


class WordCheckTests(unittest.TestCase):
    def setUp(self):
        self.unread = ai_claims.UnreadCV(READ, UNREAD)

    def test_advice(self):
        for text in UNTRUE_ADVICE:
            self.assertTrue(self.unread.contradicts(text), text)
        for text in (*TRUE_ADVICE, *NOT_COVERED):
            self.assertFalse(self.unread.contradicts(text), text)

    def test_letters(self):
        for text in DENIALS:
            self.assertTrue(self.unread.disowns(text), text)
        for text in NOT_DENIALS:
            self.assertFalse(self.unread.disowns(text), text)

    def test_placeholders(self):
        for text in ('Not stated in the CV', 'None listed', '(Not provided)', 'Education: not specified', 'None', 'N/A',
                     'No qualifications given in CV.'):
            self.assertTrue(self.unread.is_placeholder(text), text)
        for text in ('BSc Mathematics, Example University', 'Northern College, Leeds', 'Notation and music theory'):
            self.assertFalse(self.unread.is_placeholder(text), text)

    def test_nothing_is_touched_when_all_of_the_cv_was_read(self):
        for unread in (ai_claims.UnreadCV(CV, ''), ai_claims.UnreadCV(CV, ' \n ')):
            for text in (*UNTRUE_ADVICE, *DENIALS, 'Not stated'):
                self.assertFalse(unread.contradicts(text) or unread.disowns(text) or unread.is_placeholder(text), text)

    def test_only_the_wrong_sentence_goes(self):
        wrong = lambda s: 'bad' in s
        for text, left in (
            ('One. This is bad. Two.\n\nThree.', 'One. Two.\n\nThree.'), ('All bad.\n\nTwo.', 'Two.'),
            ('At Example Ltd. Sam was bad, e.g. Tuesday. Two.', 'Two.'), ('Good  spacing.  Kept.', 'Good  spacing.  Kept.'),
            ('Is it bad? Yes! 4,000 rows.', 'Yes! 4,000 rows.'),
            ('I led approx. 20 people, bad. I met Mr. Smith.', 'I met Mr. Smith.'),
            ('She said \u201cwell done.\u201d This is bad. Next.', 'She said \u201cwell done.\u201d Next.'),
            ('Space\n\n\n\nkept ', 'Space\n\n\n\nkept ')):
            self.assertEqual(ai_claims.without(text, wrong), (left, left != text))

    def test_awkward_cvs(self):
        def says(read, unread, text):
            return ai_claims.UnreadCV(read, unread).contradicts(text)
        # An ordinary word early on does not stand for a heading or a tool further down.
        read = 'Taught special education classes and gave pupils access to a high degree of support.'
        for text in ('No education section is listed.', 'Your degree is not stated.', 'Access is not mentioned.'):
            self.assertTrue(says(read, 'EDUCATION\nBA English\nTOOLS\nAccess, Zoom', text), text)
        self.assertTrue(says('x', 'Used Snowplow/Fivetran daily.', 'Snowplow is not mentioned.'))
        # Another product from the same maker is not the same thing.
        for text in ('Add Microsoft Azure if you have used it.', 'Google Analytics is missing.'):
            self.assertFalse(says('x', 'SKILLS\nMicrosoft Office, Google Sheets', text), text)
        self.assertTrue(says('x', 'SKILLS\nMicrosoft Office, Google Sheets', 'Google Sheets is missing.'))

    def test_single_look_ups_agree_with_reading_the_whole_cv(self):
        text = CV + 'No experience with Sage 50. Certified in PRINCE2. Languages: Go, French.\n'
        found, terms = extract_keywords_from_text(text), CVTerms(text)
        for kind, vocabulary in _VOCABULARY:
            self.assertEqual({term for term in vocabulary if terms.has(kind, term)}, found[kind])
        self.assertTrue(terms.has('education', 'bachelor'))
        self.assertFalse(CVTerms(READ).has('education', 'bachelor'))

    def test_the_cv_is_never_read_for_every_term_we_know(self):
        """That took a tenth of a second for each AI call on a long CV, on top of
        the scan's own reading, and made the budget's load test 100 times slower."""
        def short_only(text, **options):
            self.assertLess(len(text), 300)
            return extract_keywords_from_text(text, **options)
        with patch.object(ai_claims, 'extract_keywords_from_text', short_only):
            unread = ai_claims.UnreadCV(READ, UNREAD)
            self.assertTrue(unread.contradicts('Tableau is missing.') and unread.disowns('I lack Tableau.'))

    def test_a_name_on_the_cut_is_still_found(self):
        for lead in ('- Built services in Node.js and Express', 'Built services in Kubernetes and Express'):
            for limit in range(200, 260):
                text = '- Wrote reports\n' * 5 + 'word ' * 24 + lead + ' daily' * 40
                sent = ai_input.PromptText()
                read = sent.cv(text, limit)
                self.assertLessEqual(len(read), limit)
                self.assertTrue(text.startswith(read) and text.endswith(sent.cv_unread))
                term = 'Node.js' if 'Node' in lead else 'Kubernetes'
                if term not in read:
                    self.assertIn(term, sent.cv_unread)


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

    def test_the_scan_is_given_our_matched_keywords_it_cannot_see(self):
        for clinic in (False, True):
            self.scan(SCAN, clinic=clinic)
            line = re.search(r'\nALREADY IN THE CV, .*?: (.*?)\. Do not', self.prompts[-1])[1]
            for term in ('Tableau', 'Kubernetes', 'stakeholder management'):
                self.assertIn(term, line)
            for term in ('SQL', 'Snowflake', 'Snowplow'):
                self.assertNotIn(term, line)
        self.scan(SCAN, cv='Wrote SQL.')
        self.assertNotIn('ALREADY IN THE CV', self.prompts[-1])

    def untrue_scan(self):
        reply = copy.deepcopy(SCAN)
        wrong = 'Tableau is not mentioned in the CV.'
        reply['summary'] = f'Good SQL. {wrong} Snowflake is missing.'
        for field in ('strengths', 'quick_wins', 'cover_letter_points'):
            reply[field] = [wrong, *SCAN[field]]
        reply['critical_improvements'] = [
            {'section': 'Skills', 'issue': wrong, 'suggestion': 'Say where you used it.', 'priority': 'high'},
            {'section': 'Skills', 'issue': 'No Snowplow experience is shown.', 'suggestion': 'Say where you used it.', 'priority': 'high'},
            {'section': 'Education', 'issue': 'None listed.', 'suggestion': 'Add it.', 'priority': 'high'},
            *SCAN['critical_improvements']]
        reply['rewrite_suggestions'] = [{'section': 'Skills', 'current_issue': 'No Tableau.', 'suggested_approach': 'Fix.'},
                                        *SCAN['rewrite_suggestions']]
        reply['keyword_suggestions'] = [{'keyword': k, 'where_to_add': 'Skills', 'how_to_add': 'Describe a task.'}
                                        for k in ('Tableau', 'tableau', 'K8s', 'Snowflake')]
        return reply

    def test_untrue_advice_is_taken_out_of_a_long_cv_scan(self):
        for clinic in (False, True):
            result = self.scan(self.untrue_scan(), clinic=clinic)
            self.assertTrue(result['ai_powered'])
            self.assertNotRegex(' '.join(strings({k: result[k] for k in SCAN})), 'Tableau|Snowplow')
            self.assertEqual(result['summary'], 'Good SQL. Snowflake is missing.')
            self.assertEqual([k['keyword'] for k in result['keyword_suggestions']], ['Snowflake'])
            for field in ('strengths', 'quick_wins', 'cover_letter_points', 'critical_improvements', 'rewrite_suggestions'):
                # The sample reply itself says "Add Tableau if you have used it".
                self.assertEqual(result[field], [item for item in SCAN[field] if 'Tableau' not in str(item)], field)
        self.assertEqual(len(self.cached), 1)
        self.assertNotIn('Tableau', json.dumps(self.cached[0][1]))

    def test_a_scan_with_only_untrue_advice_is_the_rule_based_report(self):
        reply = {**SCAN, **{field: [] for field in ai_analyzer._ADVICE_LISTS}, 'quick_wins': ['Add Tableau.']}
        result = self.scan(reply)
        self.assertFalse(result['ai_powered'])
        self.assertNotIn('Add Tableau.', result['quick_wins'])
        self.assertNotIn('api_error', result)
        self.assertIn('uses our own rules instead', result['partial_note'])
        self.assertEqual(len(self.cached), 1)  # the same scan again must not be billed again

    def test_a_part_left_with_nothing_is_named(self):
        result = self.scan({**SCAN, 'quick_wins': ['Add Tableau.'], 'summary': 'Tableau is missing.'})
        self.assertEqual(result['quick_wins'], [])
        self.assertIn('the part it had not read: improvements to start with.', result['partial_note'])
        self.assertNotIn('We left', self.scan(SCAN)['partial_note'])

    def test_a_mixed_up_field_name_is_read_before_the_check(self):
        """#198 and #192 together: an entry with the other list's names is
        kept, and is still checked against the unread part."""
        good = {'section': 'Experience', 'issue': 'No numbers.', 'suggestion': 'Add one.'}
        wrong = {'section': 'Skills', 'issue': 'Tableau is not mentioned.', 'suggestion': 'Say where you used it.'}
        kept = {'section': 'Experience', 'current_issue': 'No numbers.', 'suggested_approach': 'Add one.'}
        result = self.scan({**SCAN, 'rewrite_suggestions': [wrong, good]})
        self.assertEqual(result['rewrite_suggestions'], [kept])
        self.assertNotIn('did not come through', result['partial_note'])
        self.assertEqual(len(self.cached), 1)
        # "Some of" counts what is left on the page after the check.
        broken = {'section': 'Profile'}
        self.assertIn('some of the section rewrites', self.scan({**SCAN, 'rewrite_suggestions': [good, broken]})['partial_note'])
        note = self.scan({**SCAN, 'rewrite_suggestions': [wrong, broken]})['partial_note']
        self.assertIn('did not come through: section rewrites.', note)

    def test_a_cv_of_normal_length_keeps_every_word(self):
        reply = self.untrue_scan()
        result = self.scan(reply, cv='Wrote SQL.')
        self.assertEqual({k: result[k] for k in SCAN}, reply)
        letter = LIVE_LETTER.replace(' \u2014 ', ', ')
        self.assertEqual(self.letter(letter, cv='Wrote SQL.'), {'cover_letter': letter})
        spaced = self.letter('Para one.\n\n\u2014\n\nPara two.', cv='Wrote SQL.')
        self.assertNotIn('note', spaced)
        sections = {**FAKES['clinic_rewrite'], 'education': ['Not stated']}
        self.assertEqual(self.rewrite(sections, cv='Wrote SQL.'), {'sections': sections})

    def test_the_letter_sent_live_no_longer_says_i_dont_know_tableau(self):
        result = self.letter(LIVE_LETTER)
        self.assertNotIn('Tableau', result['cover_letter'])
        self.assertIn('back to its source.\n\nI\'d welcome the chance', result['cover_letter'])
        self.assertIn('Your CV is long', result['note'])
        self.assertIn('Check the letter against your full CV before you send it', result['note'])
        self.assertIn('We took out wording that said you lack something your CV has', result['note'])
        self.assertEqual(self.cached[-1][1], result)
        self.assertNotIn('We took out', self.letter(FAKES['cover_letter'])['note'])

    def test_a_canva_ready_version_has_no_stand_ins(self):
        good = FAKES['clinic_rewrite']
        result = self.rewrite({**good, 'education': ['Not stated in the CV'], 'skills': [*good['skills'], 'Tableau (not shown)'],
                               'summary': good['summary'] + ' No degree listed.'})
        self.assertEqual(result['sections'], {**good, 'education': []})
        self.assertIn('missing from this version: education.', result['note'])
        stand_in = {'heading': 'Not stated in the CV', 'bullets': ['Not stated', 'No Tableau experience listed']}
        self.assertEqual(self.rewrite({**good, 'experience': [*good['experience'], stand_in]})['sections'], good)
        self.assertIn('missing from this version: experience.', self.rewrite({**good, 'experience': [stand_in]})['note'])

    def test_clinic_details_stay_out_of_the_prompt(self):
        """The unread part is only ever sent as names from our own keyword list."""
        self.scan(SCAN, cv=READ + 'Call Pat Private on 07700 900123, pat@example.com, passport P 12345678. Tableau.', clinic=True)
        for text in ('Private', '07700', 'pat@', '12345678'):
            self.assertNotIn(text, self.prompts[-1])
        self.assertIn('Tableau', self.prompts[-1].split('ALREADY IN THE CV')[1])

    def test_no_em_dash_in_a_tip_or_letter_or_in_what_claude_is_shown(self):
        dash = '\u2014'
        for name in ('scan', 'clinic scan', 'letter'):
            self.calls()[name]()
            self.assertNotIn(dash, self.prompts[-1], name)
            self.assertRegex(self.prompts[-1], '(?i)never use an em dash', name)
        with patch.dict(MATCH, overall_score=None):
            self.scan(SCAN)
        self.assertNotIn(dash, self.prompts[-1])
        for text, shown in ((f'Tidy {dash} then send', 'Tidy, then send'), (f'fast{dash}and good', 'fast, and good'),
                            (f'2019{dash}2023', '2019 to 2023'),
                            (f'Jan 2021 {dash} Present', 'Jan 2021 to Present'), (f'Jan 2021 {dash} Mar 2023', 'Jan 2021 to Mar 2023'),
                            (f'done in 2023 {dash} 3 months early', 'done in 2023, 3 months early'),
                            (f'up in 2024 {dash} 40% more', 'up in 2024, 40% more'), (f'{dash} Item', 'Item'), (f'Done {dash}', 'Done'),
                            (f'Yes, {dash} so', 'Yes, so'), (f'One{dash}\nTwo', 'One\nTwo'), ('well-known 2019\u20132023', 'well-known 2019\u20132023')):
            self.assertEqual(self.scan({**SCAN, 'strengths': [text]}, cv='x')['strengths'], [shown])
            self.assertEqual(self.letter(text, cv='x')['cover_letter'], shown)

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
