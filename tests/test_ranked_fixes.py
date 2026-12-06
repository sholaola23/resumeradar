"""Ranked fix list and career-changer mode. Offline: no keys, no network, no AI."""
import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    import app as product
from backend import fix_ranker, funnel_metrics, keyword_engine as engine, transferable_skills as bridges

ROOT = Path(__file__).resolve().parents[1]

TEACHER_CV = """Jane Doe
jane@example.com | 07700 900000 | linkedin.com/in/janedoe
Experience
Primary School Teacher, Oakfield Primary, 2018-2025
- Taught classes of 30 pupils across Key Stage 2
- Liaised with parents and external agencies on pupil support
- Tracked pupil progress data and planned interventions
- Organised school trips and fundraisers for 200 families
- Handled complaints from parents calmly
- Safeguarding lead; kept accurate records
Education
BA Primary Education
Skills
Microsoft Excel, Google Workspace"""

COORDINATOR_JOB = """Junior Project Coordinator
We are looking for a Junior Project Coordinator to join our operations team.
Requirements: stakeholder management, project management and strong communication are essential.
You must have conflict resolution skills and experience with compliance.
Analytical skills are a plus. Experience with Jira and agile is preferred.
You will support delivery across departments and report progress to managers."""


def demo():
    script = (ROOT / 'static/js/app.js').read_text()
    resume = re.search(r'const DEMO_RESUME\s*=\s*`(.*?)`', script, re.S).group(1)
    jd = re.search(r'const DEMO_JOB\s*=\s*`(.*?)`', script, re.S).group(1)
    return resume, jd


def scan(resume, jd):
    with patch.object(product, 'get_ai_suggestions', return_value={'ai_powered': False}) as ai:
        data = product.app.test_client().post('/api/scan', data={'resume_text': resume, 'job_description': jd}).get_json()
    return data, ai


class TransferableTableTests(unittest.TestCase):
    def test_every_target_is_a_recognised_term(self):
        vocab = engine.TECHNICAL_SKILLS | engine.SOFT_SKILLS | engine.CERTIFICATIONS | engine.EDUCATION_KEYWORDS
        self.assertFalse(set(bridges.TRANSFERABLE_PHRASES) - vocab)

    def test_teacher_wording_bridges_to_the_jobs_words(self):
        data, _ = scan(TEACHER_CV, COORDINATOR_JOB)
        found = {item['keyword']: item['cv_phrase'] for item in data['transferable_skills']}
        self.assertEqual(found['stakeholder management'], 'Liaised with parents')
        self.assertEqual(found['conflict resolution'], 'Handled complaints')
        self.assertEqual(found['project management'], 'Organised school trips')
        self.assertEqual(found['compliance'], 'Safeguarding')

    def test_a_bridge_never_changes_the_score(self):
        data, _ = scan(TEACHER_CV, COORDINATOR_JOB)
        self.assertTrue(data['transferable_skills'])
        for item in data['transferable_skills']:
            self.assertIn(item['keyword'], data['missing_keywords'][item['category']])
        resume_kw = engine.extract_keywords_from_text(TEACHER_CV)
        job_kw = engine.extract_keywords_from_text(COORDINATOR_JOB, strict=True)
        self.assertEqual(data['match_score'], engine.calculate_match(resume_kw, job_kw)['overall_score'])

    def test_only_missing_terms_get_a_bridge(self):
        cv = TEACHER_CV + "\nStrong stakeholder management."
        data, _ = scan(cv, COORDINATOR_JOB)
        self.assertNotIn('stakeholder management', {item['keyword'] for item in data['transferable_skills']})

    def test_denied_experience_is_not_a_bridge(self):
        job = COORDINATOR_JOB + "\nGood prioritization is essential."

        def bridged(cv):
            match = engine.calculate_match(engine.extract_keywords_from_text(cv),
                                           engine.extract_keywords_from_text(job, strict=True))
            self.assertIn('prioritization', match['missing_keywords']['soft_skills'])
            return 'prioritization' in {item['keyword'] for item in bridges.find_bridges(cv, match)}

        self.assertTrue(bridged(TEACHER_CV + "\n- Triaged incoming cases"))
        self.assertFalse(bridged(TEACHER_CV + "\n- No experience of triage yet"))

    def test_a_denial_must_be_just_before_the_phrase(self):
        match = {'missing_keywords': {'soft_skills': ['conflict resolution', 'prioritization']}}
        found = lambda cv: {b['keyword'] for b in bridges.find_bridges(cv, match)}
        self.assertEqual(found('- Never missed a shift and handled customer complaints daily'), {'conflict resolution'})
        self.assertEqual(found('- Worked without supervision, triaged patients'), {'prioritization'})
        self.assertEqual(found("- Didn't handle complaints"), set())
        self.assertEqual(found('- No longer handled complaints'), set())

    def test_terms_the_job_does_not_ask_for_get_no_bridge(self):
        job = ("Requirements: Python, SQL, AWS, Docker, Kubernetes, Terraform, Java, React and Linux are essential. "
               "Compliance experience is not required. Conflict resolution is nice to have.")
        cv = TEACHER_CV + "\n- Health and safety checks"
        data, _ = scan(cv, job)
        keywords = {item['keyword'] for item in data['transferable_skills']}
        self.assertNotIn('compliance', keywords)
        recommended = {item['keyword'] for item in data['priority_recommendations']}
        self.assertTrue(keywords <= recommended)

    def test_suggestion_never_promises_outcomes(self):
        data, _ = scan(TEACHER_CV, COORDINATOR_JOB)
        for item in data['transferable_skills'] + data['ranked_fixes'] + data['ranked_fixes_career']:
            text = ' '.join(str(item.get(key, '')) for key in ('title', 'reason', 'suggestion')).lower()
            self.assertNotRegex(text, r'interview|hired|get the job|ats score')


class RankedFixTests(unittest.TestCase):
    def test_scan_returns_both_lists_without_calling_ai_for_them(self):
        resume, jd = demo()
        data, ai = scan(resume, jd)
        self.assertEqual(ai.call_count, 1)  # the existing suggestions call only
        self.assertTrue(data['ranked_fixes'])
        self.assertLessEqual(len(data['ranked_fixes']), fix_ranker.MAX_FIXES)
        self.assertLessEqual(len(data['ranked_fixes_career']), fix_ranker.MAX_FIXES)

    def test_demo_keeps_the_priority_order_for_keywords(self):
        resume, jd = demo()
        data, _ = scan(resume, jd)
        keywords = [item['keyword'] for item in data['ranked_fixes'] if item['kind'] == 'add']
        priorities = [item['keyword'] for item in data['priority_recommendations']]
        self.assertEqual(keywords, [k for k in priorities if k in keywords])
        self.assertEqual(keywords[0], 'typescript')

    def test_points_match_rescoring_with_that_term(self):
        resume, jd = demo()
        data, _ = scan(resume, jd)
        first = next(item for item in data['ranked_fixes'] if item['kind'] == 'add')
        resume_kw = engine.extract_keywords_from_text(resume)
        resume_kw[first['category']].add(first['keyword'])
        rescored = engine.calculate_match(resume_kw, engine.extract_keywords_from_text(jd, strict=True))
        self.assertAlmostEqual(first['points'], round(rescored['overall_score'] - data['match_score'], 1), places=1)
        self.assertGreater(first['points'], 0)

    def test_required_before_preferred_and_critical_first(self):
        cv = TEACHER_CV.replace('jane@example.com | ', '')
        data, _ = scan(cv, COORDINATOR_JOB)
        fixes = data['ranked_fixes']
        self.assertEqual(fixes[0]['kind'], 'format')  # no email address
        tiers = [fix_ranker._TIER[item['priority']] for item in fixes]
        self.assertEqual(tiers, sorted(tiers))

    def test_career_mode_puts_rewording_first_within_its_tier(self):
        data, _ = scan(TEACHER_CV, COORDINATOR_JOB)
        standard, career = data['ranked_fixes'], data['ranked_fixes_career']
        self.assertNotIn('reword', {item['kind'] for item in standard})
        required = [item for item in career if item['priority'] == 'required']
        kinds = [item['kind'] for item in required]
        self.assertEqual(kinds, sorted(kinds, key=lambda kind: kind != 'reword'))
        self.assertIn('reword', kinds)
        self.assertEqual({(i['keyword'], i['priority']) for i in standard if 'keyword' in i},
                         {(i['keyword'], i['priority']) for i in career if 'keyword' in i})

    def test_no_score_means_no_points(self):
        match = {'overall_score': None, 'missing_keywords': {}}
        recs = [{'keyword': 'python', 'category': 'technical_skills', 'priority': 'required'}]
        fixes = fix_ranker.rank_fixes(recs, {}, {'technical_skills': {'python'}}, match)
        self.assertIsNone(fixes[0]['points'])

    def test_numbers_fix_only_when_few_bullets_have_numbers(self):
        few = {'quantification': {'score': 20, 'total_bullets': 6, 'quantified_count': 1}}
        many = {'quantification': {'score': 80, 'total_bullets': 6, 'quantified_count': 5}}
        match = {'overall_score': 50}
        self.assertEqual([f['kind'] for f in fix_ranker.rank_fixes([], {}, {}, match, recruiter_tips=few)], ['evidence'])
        self.assertEqual(fix_ranker.rank_fixes([], {}, {}, match, recruiter_tips=many), [])


class CareerModeCountTests(unittest.TestCase):
    def test_career_mode_count_is_a_daily_total_only(self):
        self.assertIn('career_mode_on', funnel_metrics.CLIENT_EVENTS)
        self.assertIn('career_mode_on', funnel_metrics.DAILY_ONLY_EVENTS)

    def test_page_has_the_toggle_and_ranked_list(self):
        html = product.app.test_client().get('/').get_data(as_text=True)
        self.assertIn('id="careerMode"', html)
        self.assertIn("It doesn't change your score.", html)


if __name__ == '__main__':
    unittest.main()
