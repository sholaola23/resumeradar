"""Long skill lists are read in one pass, with the same results as before."""
import os
import re
import signal
import time
import unittest
from unittest.mock import patch

with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    import app as product

from backend import keyword_engine as engine

SOFT = ("communication, leadership, teamwork, problem solving, time management, project management, "
        "stakeholder management, critical thinking, adaptability, collaboration, attention to detail, "
        "negotiation, presentation, mentoring, decision making, creativity, conflict resolution, "
        "strategic planning, coaching, customer service").split(", ")
TECH = ("Python, SQL, Tableau, Power BI, Pandas, Ruby, Git, Docker, AWS, Azure, Snowflake, Airflow, "
        "Kafka, Linux, Jenkins, Terraform, Java, JavaScript, TypeScript, PostgreSQL, MySQL, MongoDB, "
        "Redis, Ansible, Django, Kubernetes, GraphQL, Angular, Selenium, Jira").split(", ")
FIFTY = SOFT + TECH
TWO_HUNDRED = FIFTY * 4
CV = ("Alex Example\nProfile\nAnalyst with six years of experience in retail.\nExperience\n"
      "Analyst, Example Ltd, 2019 to 2024\nBuilt weekly reports for the sales team.\nSkills\n")
JOB = "We need an analyst with SQL and Python to build weekly reports for the sales team.\n"
SECONDS = 10  # a scan takes well under 1 second; the rest is room for a slow machine


class TooSlow(BaseException):
    """Not an Exception, so the route's own error handling can't hide it."""


class _Limit:
    """Stop the code inside after `seconds`, and fail the test."""

    def __init__(self, seconds):
        self.seconds = seconds

    def _stop(self, *_):
        raise TooSlow(f"took over {self.seconds} seconds")

    def __enter__(self):
        self.old = signal.signal(signal.SIGALRM, self._stop)
        signal.setitimer(signal.ITIMER_REAL, self.seconds)

    def __exit__(self, kind, error, _):
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, self.old)
        if kind is TooSlow:
            raise AssertionError(str(error))


class LongSkillListScanTests(unittest.TestCase):
    """Through the real scan route, with a fake AI."""

    def setUp(self):
        product.app.config['TESTING'] = True
        product.limiter.enabled = False
        self.addCleanup(setattr, product.limiter, 'enabled', True)
        fake_ai = patch.object(product, 'get_ai_suggestions', return_value={"summary": "ok"})
        fake_ai.start()
        self.addCleanup(fake_ai.stop)
        self.client = product.app.test_client()

    def _scan(self, cv, job):
        with _Limit(SECONDS):
            response = self.client.post('/api/scan', data={'resume_text': cv, 'job_description': job})
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def test_fifty_and_two_hundred_skills_on_one_cv_line(self):
        for skills in (FIFTY, TWO_HUNDRED):
            with self.subTest(skills=len(skills)):
                result = self._scan(CV + ", ".join(skills), JOB)
                self.assertEqual(result['matched_keywords']['technical_skills'], ['python', 'sql'])

    def test_fifty_and_two_hundred_skills_on_one_job_ad_line(self):
        for skills in (FIFTY, TWO_HUNDRED):
            with self.subTest(skills=len(skills)):
                result = self._scan(CV + "Python, SQL", JOB + "Skills: " + ", ".join(skills))
                self.assertIn('docker', result['missing_keywords']['technical_skills'])

    def test_long_lists_in_both(self):
        for skills in (FIFTY, TWO_HUNDRED):
            with self.subTest(skills=len(skills)):
                line = ", ".join(skills)
                result = self._scan(CV + line, JOB + line)
                self.assertEqual(result['missing_keywords']['technical_skills'], [])
                self.assertEqual(result['missing_keywords']['soft_skills'], [])

    def test_a_list_split_over_lines(self):
        self._scan(CV + ",\n".join(TWO_HUNDRED), JOB)


class DeniedListTests(unittest.TestCase):
    """The rewritten list reader still takes out the skills a CV says it lacks."""

    def _read(self, text, seconds=SECONDS):
        with _Limit(seconds):
            read = engine._positive_evidence(text.lower())
        self.assertEqual(len(read), len(text))
        return read

    def test_every_term_in_a_long_denied_list_is_taken_out(self):
        for ending in (": none", " - no experience", " not yet"):
            with self.subTest(ending=ending):
                read = self._read("Built reports. " + ", ".join(TWO_HUNDRED) + ending + ". Uses Excel")
                self.assertEqual(read.split(), ["built", "reports.", ".", "uses", "excel"])

    def test_each_way_of_joining_a_denied_list(self):
        for joiner in (", ", ",", " and ", " or ", ", and ", ", or ", "/", " / ", " (", ",\n"):
            with self.subTest(joiner=joiner):
                self.assertEqual(self._read(f"Docker{joiner}Jenkins{joiner}SQL: none").strip(), "")

    def test_only_the_list_before_the_denial_goes(self):
        self.assertEqual(self._read("Python, SQL; Docker, Jenkins: none").split(), ["python,", "sql;"])

    def test_terms_that_can_be_read_two_ways(self):
        # "disciplinary and grievance" is one term, and also two terms joined by "and".
        phrase = "disciplinary and grievance, "
        self._read(phrase * 100 + "x")
        self.assertEqual(self._read(phrase * 100 + "SQL: none").strip(), "")

    def test_a_denied_card_written_as_one_term_is_not_held(self):
        # "ecs" and "cscs" are terms, but only the whole "ECS/CSCS gold card" reaches the denial.
        for line in ("ECS/CSCS gold card: none", "ECS or CSCS gold card: none", "ECS/CSCS gold card - not yet",
                     "ECS and CSCS blue card: none", "JIB ECS/CSCS gold card: working towards",
                     "SQL, ECS/CSCS gold card: none", "Inspection and testing, ECS or CSCS white card: none"):
            with self.subTest(line=line):
                self.assertEqual(self._read(line).strip(), "")
                found = engine.extract_keywords_from_text(line)
                self.assertEqual(found["certifications"], set())
        held = engine.extract_keywords_from_text("ECS/CSCS gold card")
        self.assertEqual(held["certifications"], {"ecs card", "cscs"})

    def test_a_list_reads_the_same_whichever_way_its_terms_split(self):
        # Checked against the pattern this replaced.
        cases = {
            "level 3 diploma in health and safety, sql: none": "",
            "testing and inspection, inspection and testing: none": "",
            "worked with sales, police and social workers: none": "",
            "python; moving and handling, disciplinary and grievance - no experience": "python;",
        }
        for line, left in cases.items():
            with self.subTest(line=line):
                self.assertEqual(self._read(line).strip(), left)

    def test_a_cv_full_of_skills_up_to_the_size_limit(self):
        for repeated in (", ".join(FIFTY) + ", ", "msc, ", "BSc or ", "BSc (", "java/",
                         "ECS/CSCS gold card, ", "MFA, ", "LLM, ", "MPH, ", "Java、", "Java，"):
            with self.subTest(repeated=repeated[:20]):
                line = (repeated * product.MAX_RESUME_CHARS)[:product.MAX_RESUME_CHARS - 2]
                self._read(line + " x")
                self._read(line.rstrip(" ,(/") + ": none")


class LongRunTests(unittest.TestCase):
    """Long runs of spaces, marks, letters or digits are read once, not once from each character."""

    def _quick(self, read, *args):
        start = time.perf_counter()
        with _Limit(SECONDS):
            result = read(*args)
        self.assertLess(time.perf_counter() - start, 1)
        return result

    def test_runs_in_a_job_ad(self):
        gap = " " * 19_000
        self.assertIsNone(self._quick(engine._heading_kind, "x" + gap + "y"))
        self.assertIsNone(self._quick(engine._heading_kind, "x" + ":*#_" * 4_750 + "y"))
        for pattern in (engine._RELATED_FIELD, engine._CERT_LEVEL_AFTER, engine._SOFTER_AFTER,
                        engine._CERT_JOIN, engine._CERT_SAME, engine._ABOUT_HEADING):
            with self.subTest(pattern=pattern.pattern[:40]):
                self.assertIsNone(self._quick(pattern.fullmatch, gap + "y"))
        self.assertIsNone(self._quick(engine._EXAMPLE_LIST_LEAD.search, "tools like" + gap + "y"))

    def test_runs_in_a_cv(self):
        self.assertFalse(self._quick(engine.analyze_ats_formatting, "a" * 49_000)["has_contact_info"]["email"])
        self.assertEqual(self._quick(engine.check_bullet_quantification, "- " + "1" * 49_000)["quantified_count"], 0)
        self._quick(engine._positive_evidence, "no python," + "\n \n" * 10_000 + "x")
        for before in ("python", "JIB", "learning", "learning:", "no", "not yet", "working towards", "BSc or", "BSc (",
                       "studying", "studying for", "\nlearning", "doctor of"):
            with self.subTest(before=before):
                self._quick(engine._positive_evidence, before + "\n \n" * 10_000 + "x")
                self._quick(engine._positive_evidence, before + "\t" * 30_000 + "x")

    def test_letters_that_may_be_a_degree(self):
        for part in ("M", "M ", "M.", "MA ", "MSc", "M.A.\n", "D.", "Dr ", "Master ", "master of ", "master's ", "No MA ", "DBA University\n", "MXY\n",
                     "University\n", "Mab", "graduate ", "doctor\t", "MA a b ", "\t", "MA\t"):
            with self.subTest(part=part):
                self._quick(engine._possible_degree_levels, (part * 50_000)[:50_000])
        self._quick(engine._possible_degree_levels, "MA" + "\t" * 40_000 + "x")

    def test_a_gap_inside_any_term_that_allows_one(self):
        # Every place a term's own pattern allows any amount of space, taken from the
        # vocabulary so a new term is covered too. Three gap lengths, up to the size limit.
        gapped = [alias for aliases in engine.TERM_ALIASES.values() for alias in aliases if r"\s*" in alias]
        self.assertGreaterEqual(len(gapped), 6)
        openings = ("ci{}/cd", "ci/{}cd", "p{}and l", "p and{}l", "jib{}/ecs card", "jib/{}ecs card",
                    "ecs{}/cscs card", "ecs or{}cscs card", "continuous integration{}and deployment",
                    "continuous integration and{}continuous delivery", "organised{}, x")
        for alias in gapped:
            self.assertTrue(any(re.search(alias, opening.format("  ")) for opening in openings),
                            f"add a line with a gap for {alias}")
        for opening in openings:
            for size in (6_000, 24_000, 49_000):
                gap = "\n \n" * (size // 3)
                with self.subTest(opening=opening, size=size):
                    self._quick(engine._positive_evidence, opening.format(gap) + ", x")
                    self._quick(engine._positive_evidence, opening.format(gap) + ": none")

    def test_headings_emails_and_numbers_read_as_before(self):
        for line in ("## Desirable:", "**Desirable**", "Desirable : ", "  # Desirable **\n"):
            self.assertEqual(engine._heading_kind(line), "desirable", line)
        for text, found in (("a.b-c@example.co.uk", True), ("a@b", False), ("@example.com", False)):
            self.assertEqual(engine.analyze_ats_formatting(text)["has_contact_info"]["email"], found, text)
        for text, found in (("- Cut waiting times by 120 %", 1), ("- Led a team of 12 people", 0),
                            ("- Supported 1500 customers a week", 1)):
            self.assertEqual(engine.check_bullet_quantification(text)["quantified_count"], found, text)


if __name__ == '__main__':
    unittest.main()
