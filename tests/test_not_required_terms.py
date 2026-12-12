"""A job ad term marked "not required" must not count against the CV.

Regression for the overnight release check (12 Dec 2026): "Jenkins is not
required" dropped the score from 75 to 60 and showed Jenkins as missing in
the evidence, while the advice already left it out. The score, the evidence,
the job view and the advice now read the ad through one helper.

Every CV and job line here is made up.
"""
import json
import os
import unittest
from unittest.mock import patch

with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    import app as product
from backend import keyword_engine as engine

CV = ("Alex Example\nLeeds\n\nExperience\nExample Ltd, 2020 to 2024\n"
      "Operated Kubernetes workloads with Python and Docker.\n"
      "Looked after the team rota and the weekly status notes for the group.")


def job_ad(extra):
    ad = "Platform Engineer\n\nRequirements:\n- Kubernetes\n- Python\n- Docker\n- Terraform\n"
    return ad + ("\n" + extra + "\n" if extra else "")


def scan(job_description):
    with patch.dict(os.environ, {}, clear=True):
        response = product.app.test_client().post(
            '/api/scan', data={'resume_text': CV, 'job_description': job_description})
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def mentions_jenkins(value):
    return 'jenkins' in json.dumps(value).lower()


class ReleaseCheck(unittest.TestCase):
    """The six cases from the release check, through the real scan route."""

    CASES = (
        # (line added under the requirements, expected score, Jenkins asked for)
        ("", 75, False),
        ("Jenkins is required.", 60, True),
        ("Jenkins experience is essential.", 60, True),
        ("Jenkins is not required.", 75, False),
        ("Jenkins is not necessary.", 75, False),
        ("No Jenkins experience required.", 75, False),
    )

    def test_score_evidence_job_view_and_advice_agree(self):
        for line, score, asked in self.CASES:
            with self.subTest(line=line or "(no Jenkins line)"):
                data = scan(job_ad(line))
                self.assertEqual(data['match_score'], score)
                self.assertEqual(mentions_jenkins(data['missing_keywords']), asked)
                self.assertEqual(mentions_jenkins(data['match_evidence']), asked)
                self.assertEqual(mentions_jenkins(data['priority_recommendations']), asked)
                marked = [seg for seg in data['job_description_view'] if seg.get('keyword') == 'jenkins']
                self.assertEqual(bool(marked), asked)


class NotRequiredClauses(unittest.TestCase):
    def terms(self, text):
        found = engine.extract_keywords_from_text(text, strict=True)
        return {term for category in ("technical_skills", "soft_skills", "certifications", "education")
                for term in found[category]}

    def test_negated_terms_are_left_out(self):
        for line in ("- Jenkins (not required)", "You don't need Jenkins experience.",
                     "Jenkins isn't a requirement.", "Jenkins is never required.",
                     "A bachelor's degree is not necessary.", "Jenkins experience is not strictly required.",
                     "Jenkins is not required, plus a degree is not needed."):
            with self.subTest(line=line):
                self.assertEqual(self.terms(line), set())

    def test_only_the_negated_clause_goes(self):
        self.assertEqual(self.terms("Python is essential but Jenkins is not required."), {"python"})
        self.assertEqual(self.terms("Terraform and Ansible are not mandatory, but Docker is."), {"docker"})
        self.assertEqual(self.terms("No degree required. Python required."), {"python"})
        self.assertEqual(self.terms("Python is a plus but Jenkins is not required."), {"python"})
        self.assertEqual(self.terms("Kubernetes required, but no Jenkins needed."), {"kubernetes"})
        self.assertEqual(self.terms("Python skills essential, no degree required."), {"python"})

    def test_required_terms_beside_a_negation_still_count(self):
        # Code review of this fix: a whole-clause blank dropped these.
        for line, wanted in (("Overtime is not required, Python and AWS are essential.", {"python", "aws"}),
                             ("- Python (required), Jenkins (not required)", {"python"}),
                             ("A degree is not required if you have strong Python and Docker skills.",
                              {"python", "docker"}),
                             ("Candidates who do not need visa sponsorship and know Python and Docker.",
                              {"python", "docker"}),
                             # Second code review.
                             ("We use Python and AWS daily and Jenkins is not required.", {"python", "aws"}),
                             ("Python, SQL and Docker - Jenkins not required", {"python", "sql", "docker"}),
                             ("No day is the same and Python is required.", {"python"}),
                             ("There is no dress code and SQL is needed.", {"sql"}),
                             ("Our Python engineers are not required to work weekends.", {"python"}),
                             ("You do not need a degree to apply for this Python developer role.", {"python"}),
                             ("Kubernetes is not required but experience with Python is desirable.", {"python"})):
            with self.subTest(line=line):
                self.assertEqual(self.terms(line), wanted)

    def test_softer_asks_and_other_uses_of_no_still_count(self):
        self.assertEqual(self.terms("Desirable but not required: Jenkins."), {"jenkins"})
        self.assertEqual(self.terms("A Jenkins certification is not required but would be advantageous."),
                         {"jenkins"})
        self.assertEqual(self.terms("Jenkins is not essential but desired."), {"jenkins"})
        self.assertEqual(self.terms("You don't need Docker, but it would be a bonus."), {"docker"})
        self.assertEqual(self.terms("No Docker experience required, but it is a bonus."), {"docker"})

    def test_third_review_cases(self):
        for line, wanted in (("No Docker or Kubernetes experience required. Python is essential.", {"python"}),
                             ("No Docker or Kubernetes or Terraform knowledge needed.", set()),
                             ("No degree or Python experience required.", set()),
                             ("Docker is not only required, it is central to the role.", {"docker"}),
                             ("Docker (desirable, not essential)", {"docker"})):
            with self.subTest(line=line):
                self.assertEqual(self.terms(line), wanted)
        found = engine.extract_keywords_from_text(
            "Essential\nPython\nHelpful but not essential:\nDocker\nKubernetes", strict=True)
        self.assertEqual(found["desirable"], {"docker", "kubernetes"})

    def test_qa_cases_a_comma_ends_a_no_list(self):
        # QA of PR 99: a perk or exclusion before a comma is not a list of skills.
        for line, wanted in (("No agencies, Jenkins experience required.", {"jenkins"}),
                             ("No weekend work, Jenkins required.", {"jenkins"}),
                             ("Fully remote with no commute, Jenkins required.", {"jenkins"}),
                             ("No weekend work, Python and SQL required.", {"python", "sql"}),
                             ("No travel, Kubernetes required.", {"kubernetes"}),
                             ("There is no on-call rota, Python and Docker required.", {"python", "docker"}),
                             ("No Docker or Kubernetes experience required.", set())):
            with self.subTest(line=line):
                self.assertEqual(self.terms(line), wanted)

    def test_desirable_but_not_required_heading(self):
        ad = "Essential\nPython\nDesirable but not required:\nJenkins"
        self.assertEqual(engine.extract_keywords_from_text(ad, strict=True)["desirable"], {"jenkins"})

    def test_advice_reads_desirable_sections_as_preferred(self):
        for heading in ("Desirable but not required:", "Helpful but not essential:", "Desirable"):
            ad = "Requirements:\n- Kubernetes\n- Python\n\n" + heading + "\n- Jenkins"
            with self.subTest(heading=heading):
                advice = engine.analyze_requirements(CV, ad, engine.calculate_match(
                    engine.extract_keywords_from_text(CV), engine.extract_keywords_from_text(ad, strict=True)))
                self.assertEqual({item['keyword']: item['priority'] for item in advice}.get('jenkins'), 'preferred')

    def test_advice_leaves_a_desirable_section_at_the_next_heading(self):
        # QA round 2 of PR 99: essential terms after a desirable section.
        for first in ("Desirable but not required:", "Also helpful:"):
            for second in ("Essential:", "What you'll need:", "Must haves:", "Person specification:", "Key skills:",
                           "Who you are:", "About you:", "The ideal candidate:", "What we're looking for:",
                           "Your profile:", "Skills and experience:", "What you'll bring:", "Requirements:"):
                ad = ("Platform Engineer\n\nWe run a busy platform team in Leeds.\n\n" + first +
                      "\n- Jenkins\n\n" + second + "\n- Ansible\n- Kubernetes")
                with self.subTest(first=first, second=second):
                    advice = engine.analyze_requirements(CV, ad, engine.calculate_match(
                        engine.extract_keywords_from_text(CV), engine.extract_keywords_from_text(ad, strict=True)))
                    priorities = {item['keyword']: item['priority'] for item in advice}
                    self.assertEqual(priorities.get('jenkins'), 'preferred')
                    self.assertEqual(priorities.get('ansible'), 'required')

    def test_advice_work_headings_are_unspecified(self):
        for heading in ("Responsibilities:", "The role:", "What you'll do:", "About the role:"):
            ad = "Requirements:\n- Python\n\n" + heading + "\n- Ansible"
            with self.subTest(heading=heading):
                advice = engine.analyze_requirements(CV, ad, engine.calculate_match(
                    engine.extract_keywords_from_text(CV), engine.extract_keywords_from_text(ad, strict=True)))
                self.assertEqual({item['keyword']: item['priority'] for item in advice}.get('ansible'), 'unspecified')

    def test_claude_review_cases(self):
        self.assertEqual(self.terms("You don't need a degree just strong Python skills."), {"python"})
        # Claude review 2: a stated minimum is not a waiver.
        self.assertEqual(self.terms("No fewer than 2 years of Python experience required."), {"python"})
        self.assertIn("bachelor", engine.extract_keywords_from_text(
            "No less than a bachelor's degree required.", strict=True)["education"])

        def priorities_and_reasons(ad):
            advice = engine.analyze_requirements(CV, ad, engine.calculate_match(
                engine.extract_keywords_from_text(CV), engine.extract_keywords_from_text(ad, strict=True)))
            return ({item['keyword']: item['priority'] for item in advice},
                    {item['keyword']: item['reason'] for item in advice})

        _, reasons = priorities_and_reasons(
            "Requirements:\nPython is required. Jenkins is not required, but Terraform is essential.")
        self.assertIn("“Jenkins is not required, but Terraform is essential.”", reasons["terraform"])
        priorities, _ = priorities_and_reasons(
            "Requirements:\nKubernetes is a bonus, you don't need Jenkins. Terraform is required.")
        self.assertEqual(priorities["terraform"], "required")
        self.assertNotIn("jenkins", priorities)

    def test_a_not_required_label_covers_its_list(self):
        self.assertEqual(self.terms("Not required: Jenkins, Docker."), set())
        self.assertEqual(self.terms("Jenkins and Ansible are not required."), set())

    def test_advice_quotes_the_ad_as_written(self):
        ad = "Requirements:\nNo Jenkins experience required, but Python and Terraform are essential."
        advice = engine.analyze_requirements(CV, ad, engine.calculate_match(
            engine.extract_keywords_from_text(CV), engine.extract_keywords_from_text(ad, strict=True)))
        reasons = {item['keyword']: item['reason'] for item in advice}
        self.assertNotIn("jenkins", reasons)
        self.assertIn("No Jenkins experience required, but Python and Terraform are essential.", reasons["terraform"])
        self.assertEqual(self.terms("Kubernetes knowledge with no supervision required."), {"kubernetes"})

    def test_positions_still_line_up_for_the_job_view(self):
        ad = job_ad("Jenkins is not required.")
        self.assertEqual(len(engine._job_requirement_text(ad)), len(ad))
        segments = engine.locate_job_terms(ad, {'matched_keywords': {'technical_skills': ['python']},
                                                'missing_keywords': {'technical_skills': ['jenkins']}})
        self.assertEqual(''.join(seg['text'] for seg in segments), ad)
        self.assertFalse([seg for seg in segments if seg.get('keyword') == 'jenkins'])


if __name__ == '__main__':
    unittest.main()
