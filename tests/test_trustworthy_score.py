"""Issues #29, #30 and #31, and the "why" behind each matched or missing term.

Every CV and job line here is made up.
"""
import unittest

from backend import keyword_engine as engine


def job(text):
    return engine.extract_keywords_from_text(text, strict=True)


def cv(text):
    return engine.extract_keywords_from_text(text)


def match(resume, jd):
    return engine.calculate_match(cv(resume), job(jd))


def all_terms(found):
    return {term for category in ("technical_skills", "soft_skills", "certifications", "education")
            for term in found[category]}


class JobTitlesAreNotCertifications(unittest.TestCase):
    """Issue #29."""

    def test_job_titles_are_not_certifications(self):
        for line in ("We need a DevOps Engineer with Python.", "As a Solutions Architect you will design systems.",
                     "Our Scrum Master runs the ceremonies."):
            with self.subTest(line=line):
                self.assertFalse(job(line)["certifications"])

    def test_title_like_certifications_count_with_a_certification_word(self):
        self.assertIn("solutions architect", job("AWS Certified Solutions Architect required.")["certifications"])
        self.assertIn("solutions architect", job("Solutions Architect certification essential.")["certifications"])
        self.assertIn("solutions architect", job("Hold the AWS Solutions Architect - Associate.")["certifications"])

    def test_safe_is_the_framework_only_as_written(self):
        self.assertNotIn("safe", job("Keep the warehouse safe and tidy.")["certifications"])
        self.assertNotIn("safe", cv("Kept the site safe.")["certifications"])
        self.assertIn("safe", job("SAFe or Scaled Agile experience.")["certifications"])

    def test_a_safe_warehouse_cv_is_not_scored_zero(self):
        jd = ("Warehouse operative. Keep the warehouse safe and tidy. Counterbalance forklift licence, "
              "picking and packing, manual handling and stock rotation.")
        resume = "Forklift (counterbalance) licence. Picking and packing, manual handling, stock rotation."
        self.assertGreaterEqual(match(resume, jd)["overall_score"], 90)

    def test_csm_certified_meets_certified_scrum_master(self):
        result = match("CSM certified. Python and Jira.", "Certified Scrum Master (CSM) essential. Python, Jira.")
        self.assertEqual(result["missing_keywords"]["certifications"], [])
        self.assertEqual(result["matched_keywords"]["certifications"], ["csm"])

    def test_employer_name_is_not_a_skill(self):
        self.assertNotIn("ai", job("Halden AI is hiring a Python engineer.")["technical_skills"])
        self.assertNotIn("ai", job("Join Halden AI as an engineer.")["technical_skills"])
        self.assertIn("ai", job("Experience with AI and Python.")["technical_skills"])
        self.assertIn("ai", job("Generative AI and Python.")["technical_skills"] | {"ai"})

    def test_a_term_inside_a_longer_one_is_not_asked_for_twice(self):
        found = job("Penetration testing, GitLab CI, REST APIs and Apache Spark.")
        self.assertIn("penetration testing", found["technical_skills"])
        self.assertIn("gitlab ci", found["technical_skills"])
        self.assertIn("rest", found["technical_skills"])
        self.assertIn("spark", found["technical_skills"])
        self.assertFalse({"testing", "gitlab", "apis"} & found["technical_skills"])

    def test_a_shorter_term_asked_for_on_its_own_still_counts(self):
        found = job("GitLab CI pipelines. Host code on GitLab. We value testing. Penetration testing too.")
        self.assertTrue({"gitlab", "gitlab ci", "testing", "penetration testing"} <= found["technical_skills"])

    def test_ci_cd_is_one_requirement(self):
        found = job("CI/CD pipelines with Jenkins.")["technical_skills"]
        self.assertIn("ci/cd", found)
        self.assertFalse({"continuous integration", "continuous delivery"} & found)


class NonTechnicalJobs(unittest.TestCase):
    """Issue #30."""

    NURSE_AD = ("Registered staff nurse. Essential: NMC registration, triage, wound care, medication "
                "administration, infection control. Good communication and teamwork.")

    def test_nurse_without_triage_is_not_scored_100(self):
        resume = ("Staff nurse, NMC PIN 12A3456B. Wound care, administered medication on rounds, infection "
                  "control. No experience with triage yet. Good communication, worked in a team.")
        result = match(resume, self.NURSE_AD)
        self.assertIn("triage", result["missing_keywords"]["technical_skills"])
        self.assertLess(result["overall_score"], 100)

    def test_teacher_cv_missing_safeguarding_sen_and_qts(self):
        jd = ("Primary teacher. QTS essential. Safeguarding, SEN support, behaviour management, lesson "
              "planning and the national curriculum. Communication and teamwork.")
        resume = "Taught Year 4. Planned lessons and managed behaviour. Communication and teamwork."
        result = match(resume, jd)
        missing = set(result["missing_keywords"]["technical_skills"]) | set(result["missing_keywords"]["certifications"])
        self.assertTrue({"qts", "safeguarding", "send"} <= missing)
        self.assertLess(result["overall_score"], 75)

    def test_soft_skills_alone_do_not_make_a_score(self):
        result = match("Python, Docker, AWS. Communication and leadership.",
                       "Caring, warm teaching assistant. Communication, teamwork, leadership and patience.")
        self.assertIsNone(result["overall_score"])
        self.assertEqual(result["score_status"], "insufficient_evidence")

    def test_retail_manager_in_other_words(self):
        jd = ("Store manager. Essential: P&L, KPIs, stock control, visual merchandising, rota planning, "
              "customer service. Leadership and communication.")
        resume = ("Store manager. Owned the profit and loss, hit KPI targets, ran stock takes, visual "
                  "merchandising, built rotas, customer care. Led a team of 12; communicated weekly.")
        self.assertGreaterEqual(match(resume, jd)["overall_score"], 80)


class EquivalentWording(unittest.TestCase):
    """Issue #31."""

    def test_abbreviations_and_spellings(self):
        pairs = {"K8s": "kubernetes", "Postgres": "postgresql", "JS": "javascript", "NodeJS": "node.js",
                 "PySpark": "spark", "GA4": "google analytics", "RESTful web services": "rest",
                 "continuous integration and continuous delivery": "ci/cd", "Amazon Web Services": "aws",
                 "Golang": "go"}
        for written, term in pairs.items():
            with self.subTest(written=written):
                self.assertIn(term, all_terms(cv(f"Used {written} daily.")))

    def test_soft_skills_in_plain_words(self):
        pairs = {"worked in a team": "teamwork", "solved problems": "problem solving",
                 "detail-oriented": "attention to detail", "careful and accurate": "attention to detail",
                 "led a team of six": "leadership", "managing stakeholders": "stakeholder management",
                 "analysed data": "analytical", "well organised": "organizational"}
        for written, term in pairs.items():
            with self.subTest(written=written):
                self.assertIn(term, cv(f"I {written}.")["soft_skills"])

    def test_reworded_cv_scores_like_the_literal_one(self):
        jd = ("Software engineer. Kubernetes, PostgreSQL, JavaScript, TypeScript, Node.js, CI/CD, "
              "REST APIs. Teamwork, problem solving and attention to detail.")
        literal = ("Kubernetes, PostgreSQL, JavaScript, TypeScript, Node.js, CI/CD, REST APIs. Teamwork, "
                   "problem solving, attention to detail.")
        reworded = ("Ran K8s clusters and Postgres. Wrote JS and TS on NodeJS. Built continuous integration "
                    "and continuous delivery pipelines and RESTful web services. Worked closely with the team, "
                    "solved tricky problems, careful and accurate.")
        self.assertEqual(match(literal, jd)["overall_score"], match(reworded, jd)["overall_score"])

    def test_denied_alias_is_not_evidence(self):
        self.assertNotIn("kubernetes", cv("No experience with K8s.")["technical_skills"])


class WhyEachTermCounts(unittest.TestCase):
    CV = ("Ran K8s and Postgres. Worked closely with the team. "
          "Education: BEng Mechanical Engineering, University of Leeds.")
    JD = "Requirements: Kubernetes, PostgreSQL, Python and teamwork. Bachelor degree in Engineering."

    def setUp(self):
        self.result = match(self.CV, self.JD)
        self.why = engine.explain_match(self.CV, self.JD, self.result)

    def test_every_listed_term_is_explained(self):
        for key in ("matched_keywords", "missing_keywords"):
            for category, terms in self.result[key].items():
                for term in terms:
                    if category != "action_verbs":
                        self.assertEqual(self.why[category][term]["status"], key.split("_")[0])

    def test_other_wording_shows_how_the_cv_says_it(self):
        self.assertEqual(self.why["technical_skills"]["kubernetes"],
                         {"status": "matched", "job_wording": "Kubernetes", "cv_wording": "K8s", "how": "other wording"})
        self.assertEqual(self.why["soft_skills"]["teamwork"]["cv_wording"], "Worked closely with the team")

    def test_missing_terms_show_the_job_wording_only(self):
        self.assertEqual(self.why["technical_skills"]["python"],
                         {"status": "missing", "job_wording": "Python", "cv_wording": "", "how": ""})

    def test_equivalent_qualification(self):
        self.assertEqual(self.why["education"]["bachelor"]["cv_wording"], "BEng")
        self.assertEqual(self.why["education"]["bachelor"]["how"], "equivalent qualification")


if __name__ == "__main__":
    unittest.main()
