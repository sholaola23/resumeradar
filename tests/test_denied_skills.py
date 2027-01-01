"""A CV that says "no experience" with a skill does not have it, and wording
that only looks like a denial still counts (issue #220)."""
import os
import time
import unittest
from unittest.mock import patch

with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    import app as product

from backend import keyword_engine as engine
from backend import resume_parser as parser
from backend.transferable_skills import find_bridges

START = "Engineer, Example Ltd, 2019 to 2024\n"


def held(line):
    found = engine.extract_keywords_from_text(START + line)
    return set().union(*found.values())


class DeniedSkillTests(unittest.TestCase):
    def test_a_denied_skill_does_not_count(self):
        after = ["{} no experience", "{} no commercial experience", "{} no hands-on experience yet",
                 "{} no experience with it", "{} no experience using this", "{} no experience in production",
                 "{} no experience as yet", "{} no experience working with it", "{} no experience, but keen to learn", "{} not yet", "{} not used",
                 "{} never used", "{} not used professionally", "{} not yet started", "{} not yet used in production", "{} none", "{} none so far", "{} none, but learning",
                 "{} no", "{} working towards", "{} working towards the exam"]
        for mark in (" -", " –", " —", "-", "–", " --", " −", "‑", " |", ":", " :"):
            for line in after:
                line = "Kubernetes" + line.format(mark)
                with self.subTest(line=line):
                    self.assertNotIn("kubernetes", held(line))
                    self.assertNotIn("kubernetes", held(line + "\nSkills"))
                    self.assertNotIn("kubernetes", held(line + "."))

    def test_other_ways_to_deny_a_skill(self):
        for line in ("Kubernetes (no experience)", "Kubernetes (none)", "Kubernetes (not yet)",
                     "Kubernetes experience: none", "Kubernetes knowledge – none", "Kubernetes: limited",
                     "Kubernetes: limited so far", "Kubernetes: minimal, but improving", "Kubernetes no experience",
                     "Kubernetes: limited commercial experience", "Kubernetes: minimal use", "Docker, Kubernetes: none",
                     "Docker/Kubernetes (none)", "Docker and Kubernetes – no experience", "Kubernetes – \nno experience"):
            with self.subTest(line=line):
                self.assertFalse(held(line) & {"kubernetes", "docker"})

    def test_a_denied_skill_after_a_colon_does_not_count(self):
        for rest in ("none in production", "none (keen to learn)", "none/limited", "limited understanding",
                     "limited training", "limited hands-on", "limited and basic", "not yet proficient",
                     "not yet used at work", "not used at work", "no experience in my current role",
                     "no experience in the area", "no experience as a developer", "no experience with the tool",
                     "working towards proficiency"):
            with self.subTest(rest=rest):
                self.assertNotIn("kubernetes", held("Kubernetes: " + rest))

    def test_other_words_for_no_experience(self):
        for rest in ("no work experience", "no previous experience", "no relevant experience", "zero experience",
                     "never used before", "not used before", "not yet used commercially", "nil", "N/A",
                     "no experience in production", "no experience in my current role", "no experience in the area",
                     "no experience in a commercial setting", "no experience with it yet"):
            for mark in (": ", " – ", " - ", " ("):
                with self.subTest(line=mark + rest):
                    self.assertNotIn("kubernetes", held("Kubernetes" + mark + rest))
        for rest in ("no experience in live projects", "no experience in a real-world setting", "no experience in my last two roles",
                     "never used in my current role", "not yet used in my current role", "not yet a strong skill",
                     "no experience in production systems", "no experience of any kind", "limited real-world experience",
                     "limited experience in a team", "limited to basics", "limited practice time", "limited commercial support",
                     "no experience like this", "no experience during my career", "limited experience during my placement", "never used at Unilever", "never used at university", "limited to one course", "limited awareness",
                     "not yet covered in training", "limited working knowledge", "limited theoretical knowledge", "limited basic knowledge",
                     "limited to tutorials", "working towards learning it"):
            with self.subTest(rest=rest):
                self.assertNotIn("kubernetes", held("Kubernetes: " + rest))

    def test_no_experience_in_one_place_leaves_the_skill(self):
        for line, term in (("Customer service – no experience in the NHS", "customer service"),
                           ("Customer service – no experience in the care sector", "customer service"),
                           ("Customer service: no experience in an office", "customer service"),
                           ("Teamwork and communication – no experience in a care home", "communication"),
                           ("Teamwork, communication – no experience yet in retail", "communication"),
                           ("Python – no experience in production Kubernetes", "python"),
                           ("Python: no experience in our legacy COBOL", "python"),
                           ("Python: no experience in any web framework", "python"),
                           ("Python: no experience in production K8s", "python"),
                           ("Python: not yet working with Django", "python"), ("Python – none needed", "python"),
                           ("Python: never used at school, 5 years at work", "python"),
                           ("Python – no experience like shipping to a million users", "python"),
                           ("Tutor: work through exams in Python with students", "python"),
                           ("Python – not used in my current job", "python"), ("Python: not used before 2020", "python"),
                           ("Testing: nil defects", "testing"), ("Payroll: nil errors in 3 years", "payroll"),
                           ("First aid – not yet expired", "first aid")):
            with self.subTest(line=line):
                self.assertIn(term, held(line))

    def test_the_rest_of_the_line_or_the_next_line_still_counts(self):
        for line in ("Learning Kubernetes – no experience\nDocker", "Currently learning Kubernetes: no commercial experience\n\nDocker",
                     "Working towards PRINCE2 – not yet certified\nDocker", "First aid – not yet expired, Docker",
                     "CIPD – not yet chartered, Docker", "CCNA – not yet CCNP, Docker"):
            with self.subTest(line=line):
                self.assertIn("docker", held(line))
                self.assertFalse(held(line) & {"kubernetes", "prince2", "ccnp"})

    def test_a_learning_list_goes_on_after_a_denial(self):
        for line in ("Learning: Kubernetes – not yet used, Python", "Learning: Kubernetes – no experience, Python",
                     "Currently learning Kubernetes (no commercial experience) and Python"):
            with self.subTest(line=line):
                self.assertFalse(held(line) & {"kubernetes", "python"})
        for line in ("Learning: Kubernetes – not yet used\nPython", "No Docker (none), Python used daily",
                     "Moving into Kubernetes – no experience, Python"):
            with self.subTest(line=line):
                self.assertIn("python", held(line))

    def test_working_towards_a_qualification_keeps_the_skills_after_it(self):
        for line, kept in (("Working towards qualification with CIPD, Excel, customer service", {"excel", "customer service"}),
                           ("Working towards certification in PRINCE2, Python and SQL", {"python", "sql"}),
                           ("Working towards certification in PRINCE2 and ITIL, Python", {"python"})):
            with self.subTest(line=line):
                self.assertTrue(kept <= held(line))

    def test_a_denial_of_something_else_leaves_the_skill(self):
        for rest in ("no experience with COBOL", "no experience in COBOL", "no knowledge of COBOL",
                     "no experience with the COBOL language", "no experience of using COBOL", "no COBOL experience",
                     "no experience leading teams", "no experience beyond version 3", "not yet confident in COBOL",
                     "not yet certified", "no certification", "working towards certification", "never used COBOL", "not used since 2019",
                     "none of my releases failed", "no-code tools", "working towards a promotion",
                     "no. 1 in the team", "No.1 of 12 engineers", "no experience needed at my club",
                     "no experience required for juniors I trained"):
            for mark in (" - ", " – ", " — ", ": ", " ("):
                line = "Python, Docker" + mark + rest
                with self.subTest(line=line):
                    self.assertTrue({"python", "docker"} <= held(line))

    def test_the_other_skill_is_still_denied(self):
        self.assertEqual(held("Python – no experience with Docker") & {"python", "docker"}, {"python"})
        for mark in (": ", " – ", " ("):
            line = "Python" + mark + "no experience with\nDocker"
            self.assertEqual(held(line) & {"python", "docker"}, {"python"}, line)
        self.assertFalse(held("Kubernetes – no experience of\nany kind") & {"kubernetes"})
        self.assertEqual(held("Python – working towards PRINCE2") & {"python", "prince2"}, {"python"})

    def test_a_small_number_or_budget_is_an_achievement(self):
        for line, term in (("Kubernetes: minimal downtime across 40 releases", "kubernetes"),
                           ("Project management: limited budget of £5k", "project management"),
                           ("Kubernetes: minimal outages", "kubernetes"), ("Stock control: minimal losses", "stock control"),
                           ("Excel: limited knowledge of macros", "excel"),
                           ("Teamwork: working towards shared goals", "teamwork"),
                           ("Health and safety: none of my sites had an incident", "health and safety")):
            with self.subTest(line=line):
                self.assertIn(term, held(line))

    def test_every_denial_is_read_the_same_whatever_the_next_line_says(self):
        denials = [("kubernetes", "Kubernetes" + mark + rest) for mark in (": ", " – ", " ", " (") for rest in (
            "no experience", "no commercial experience", "no exposure", "not yet", "not yet used", "not used", "never used",
            "not known", "no experience.")]
        denials += [("kubernetes", "Kubernetes: " + rest) for rest in (
            "none", "limited", "limited experience", "minimal knowledge", "working towards")]
        followers = ("References on request", "Managing stock for two shops", "Building maintenance", "Training new starters",
                     "In 2019 I moved to Leeds", "With my team I ran events", "Of note: award winner", "Docker", "- Docker",
                     "Required travel: yes", "Using Excel daily", "On call every weekend", "For Example Ltd", "The team lead",
                     "Yet to be decided", "Before that, a shop assistant", "(2019 to 2024)", "Reading, running and cooking")
        for term, denial in denials:
            # A blank line in between changes nothing, so three followers are enough there.
            for gap, lines in (("\n", followers), ("\n\n", followers[:3])):
                for follower in lines:
                    with self.subTest(denial=denial, follower=follower, gap=gap):
                        found = held(denial + gap + follower)
                        self.assertNotIn(term, found)
                        if "Docker" in follower:
                            self.assertIn("docker", found)

    def test_the_next_line_is_about_something_else(self):
        for line in ("Python, Docker\nNo commercial experience yet", "CSCS card, Python, Docker\nNot qualified to drive",
                     "Python, Docker\n\nNo commercial experience yet, but I have built three apps."):
            with self.subTest(line=line):
                self.assertTrue({"python", "docker"} <= held(line))

    def test_a_dash_on_a_new_line_is_a_bullet(self):
        for mark in "-–":
            line = f"{mark} Python, Docker\n{mark} No commercial experience yet"
            with self.subTest(line=line):
                self.assertTrue({"python", "docker"} <= held(line))


class ListEndingInADenialTests(unittest.TestCase):
    """A denial after the last name in a list is about that name, unless the list was always read as denied."""

    FIRST = {"excel", "sql", "customer service"}
    LAST = ("Kubernetes", "Python", "PRINCE2", "CCNA", "First aid", "MSc", "Degree")

    def test_only_the_last_name_is_denied(self):
        endings = [mark + rest for mark in (" (", " – ") for rest in (
            "no experience", "no commercial experience", "none", "not yet", "not yet passed", "not yet used", "never used",
            "working towards", "no")]
        endings += [" - none", " - working towards", " - never used", ": never used", ": no commercial experience"]
        for start in ("Excel, SQL, customer service, ", "Excel, SQL, customer service and ", "Excel, SQL, customer service, and ",
                      "Excel, SQL,\ncustomer service, "):
            for last in self.LAST:
                for ending in endings:
                    line = start + last + ending + (")" if "(" in ending else "")
                    with self.subTest(line=line):
                        found = held(line)
                        self.assertTrue(self.FIRST <= found)
                        self.assertFalse(found & {"kubernetes", "python"})

    def test_wording_that_always_covered_the_list_still_does(self):
        for ending in (": none", ": not yet", ": limited", " - no experience", ": working towards", " not yet used"):
            for last in ("Kubernetes", "PRINCE2"):
                with self.subTest(last=last, ending=ending):
                    self.assertFalse(held("Excel, SQL, customer service, " + last + ending) & self.FIRST)

    def test_a_pair_or_two_names_for_one_thing(self):
        self.assertFalse(held("Docker and Kubernetes – no experience") & {"docker", "kubernetes"})
        self.assertEqual(held("Docker and Kubernetes (no experience)") & {"docker", "kubernetes"}, {"docker"})
        self.assertEqual(held("Excel, Docker/Kubernetes (none)") & {"excel", "docker", "kubernetes"}, {"excel"})
        self.assertIn("docker", held("Docker and PRINCE2 – no experience"))
        self.assertNotIn("docker", held("Docker and statistics – no experience"))
        self.assertEqual(held("Excel, SQL and Docker and Kubernetes – no experience") & {"excel", "sql", "docker", "kubernetes"},
                         {"excel", "sql", "docker"})

    def test_the_line_after_a_qualification_still_counts(self):
        for name in ("PRINCE2 Practitioner", "CIPD Level 5", "BSc Nursing", "PRINCE2"):
            for rest in (" – working towards", " - working towards", ": currently working towards", " (working towards",
                         " – studying", " – not yet held", " – working towards exam"):
                for gap in ("\n", "\n\n"):
                    line = name + rest + gap + "Docker and Excel"
                    with self.subTest(line=line):
                        self.assertTrue({"docker", "excel"} <= held(line))
        for line in ("I am working towards\nDocker and Excel", "- Working towards\nDocker and Excel",
                     "Gaps: no experience with\nDocker", "Cloud – have not\nused Docker", "Next steps: working towards\nDocker",
                     "Professional development: currently learning\nDocker and Excel", "Summary – keen to learn\nDocker",
                     "Areas to develop – no experience of\nDocker or Excel"):
            with self.subTest(line=line):  # the same sentence, wrapped
                self.assertFalse(held(line) & {"docker", "excel"})


class QualificationTests(unittest.TestCase):
    """Cards, certificates and degrees are read with the short list of denials, not the one for skills."""

    def test_a_qualification_is_denied_only_by_the_short_list(self):
        lines = {"cscs": "CSCS card", "prince2": "PRINCE2", "acca": "ACCA", "degree": "Degree", "msc": "MSc"}
        denied = (": none", ": not yet passed the exam", " - not yet", ": not yet", ": working towards it", " - no knowledge", ": limited")
        held_still = (" – not yet started work", " – not yet held a role", " (not yet verified by UK ENIC)", " – no commercial experience",
                      " (not yet used on site)", " – never used", " – working towards my first role")
        for term, line in lines.items():
            for rest in denied:
                # "CSCS card: none" was never read as a denial of CSCS.
                with self.subTest(line=line + rest):
                    self.assertEqual(term in held(line.replace(" card", "") + rest), False)
            for rest in held_still:
                with self.subTest(line=line + rest):
                    self.assertIn(term, held(line + rest))

    def test_a_list_of_both_is_read_twice(self):
        found = held("PRINCE2, SQL, Python – not yet used") & {"prince2", "sql", "python"}
        self.assertEqual(found, {"prince2", "sql"})
        self.assertFalse(held("PRINCE2, SQL: none") & {"prince2", "sql"})
        self.assertIn("azure", held("Azure Administrator – no commercial experience"))
        self.assertNotIn("azure", held("Azure – no commercial experience"))
        self.assertEqual(held("BSc Computer Science, Kubernetes – no experience") & {"bsc", "computer science", "kubernetes"},
                         {"bsc", "computer science"})


class DeniedAdviceTests(unittest.TestCase):
    MISSING = {"missing_keywords": {"technical_skills": ["compliance"]}}

    def test_a_denied_phrase_is_not_offered_as_evidence(self):
        for line in ("Health and safety: none", "Health and safety – no experience", "Health and safety (none)",
                     "Health and safety, COSHH: none", "Health and safety and COSHH – no experience", "Food hygiene and safeguarding – not yet"):
            with self.subTest(line=line):
                self.assertEqual(find_bridges(START + line, self.MISSING), [])

    def test_a_real_phrase_is_still_offered(self):
        for line in ("Health and safety: none of my sites had an incident", "Health and safety - no accidents in 6 years",
                     "Health and safety, COSHH – no experience", "Health and safety: none\nRan COSHH checks every week"):
            with self.subTest(line=line):
                self.assertEqual(len(find_bridges(START + line, self.MISSING)), 1)


class LongTextTests(unittest.TestCase):
    """At the CV limit, a list or gap before or after a denial is read in proportion to its length."""

    def test_long_lists_and_gaps_are_read_quickly(self):
        lists = [unit * (49_000 // len(unit)) + end for unit in ("cscs, ", "msc a b ", "python – ", "python no commercial ",
                                                                 "python (", "health and safety, ", "coshh, ")
                 for end in ("", "coshh: none")]
        gaps = [start + gap * (48_000 // len(gap)) + "x" for gap in (" ", "\n", "\n ")
                for start in ("cscs a b", "cscs gold card", "python -", "python - no", "python - no experience in",
                              "python: limited", "python: working towards", "python: no experience with", "python – not yet used", "health and safety:")]
        for text in lists + gaps:
            with self.subTest(text=text[:30], end=text[-12:]):
                started = time.time()
                engine._positive_evidence(text)
                engine._qualification_evidence(text)
                find_bridges(text, DeniedAdviceTests.MISSING)
                engine._has_phone_number(text)
                self.assertLess(time.time() - started, 10)  # takes about 1 second


class PhoneNumberTests(unittest.TestCase):
    def _phone(self, text):
        return engine.analyze_ats_formatting(text)["has_contact_info"]["phone"]

    def test_dates_and_rules_are_not_phone_numbers(self):
        for text in ("Analyst, 2019 - 2023", "2019 - 2023\n2015 - 2018", "2021\n2020\n2019", "01-2019 - 03-2023",
                     "----------", "(          )", "2019-2023 2015-2018 12", "2019 - 2023\n100 people"):
            with self.subTest(text=text):
                self.assertFalse(self._phone(text))

    def test_phone_numbers_count(self):
        for text in ("07700 900123", "+44 7700 900123", "+44 (0)20 7946 0000", "(020) 7946 0000", "07700-900-123",
                     "+65 9123 4567", "12 34 56 78", "+45 20 12 19 90", "+45 2012 1990", "2019 - 2023\n07700 900123",
                     "07700900123", "+44 7700\n900123"):
            with self.subTest(text=text):
                self.assertTrue(self._phone(text))


class LayoutTests(unittest.TestCase):
    def test_lines_holding_only_a_space_are_blank_lines(self):
        for gap in ("\n\n", "\n \n", "\n \n \n \n \n", "\n\t\n\u00a0\n \n \n", "\n\n\n\n\n"):
            with self.subTest(gap=gap):
                text = parser.clean_text("Education" + gap + "BA, History")
                self.assertEqual(text, "Education\n\nBA, History")
                self.assertIn("bachelor", held(text))

    def test_lines_starting_with_any_action_verb_count_as_bullets(self):
        for verb in sorted(engine.ACTION_VERBS):
            with self.subTest(verb=verb):
                result = engine.check_bullet_quantification(verb.capitalize() + " costs by 20% in a year")
                self.assertEqual((result["total_bullets"], result["quantified_count"]), (1, 1))

    def test_care_achievements_are_bullets(self):
        for line in ("Managed care plans for 30 clients", "Supported employment for 12 members"):
            with self.subTest(line=line):
                self.assertEqual(engine.check_bullet_quantification(line)["total_bullets"], 1)

    def test_job_titles_and_longer_words_are_not_bullets(self):
        for line in ("Supported Living Worker, Example Care", "Managed Services Engineer, Example Ltd",
                     "Managed Care Nurse, Example Ltd", "Supported Employment Officer, Example Ltd",
                     "managed the depot rota and stock",  # the second half of a wrapped bullet
                     "Ledger clerk at Example Ltd, Leeds"):
            with self.subTest(line=line):
                self.assertEqual(engine.check_bullet_quantification(line)["total_bullets"], 0)


class ScanRouteTests(unittest.TestCase):
    JOB = ("We need an engineer with Kubernetes, Docker and Python to join our friendly team in Leeds. "
           "Project management experience is essential.")
    CV = ("Sam Taylor\nLeeds\nProfile\nEngineer with six years of experience building tools for shops.\n"
          "Experience\nEngineer, Example Ltd, 2019 - 2023\nBuilt weekly reports for the sales team.\nSkills\n")

    def test_the_whole_scan_reads_the_denial(self):
        product.app.config['TESTING'] = True
        product.limiter.enabled = False
        self.addCleanup(setattr, product.limiter, 'enabled', True)
        lines = {"Python, Docker, Kubernetes": ["docker", "kubernetes", "python"],
                 "Python, Docker\nKubernetes – no experience": ["docker", "python"],
                 "Kubernetes\nPython, Docker - no experience with COBOL": ["docker", "kubernetes", "python"]}
        with patch.object(product, 'get_ai_suggestions', return_value={"summary": "ok"}):
            for line, expected in lines.items():
                with self.subTest(line=line):
                    response = product.app.test_client().post(
                        '/api/scan', data={'resume_text': self.CV + line, 'job_description': self.JOB})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(sorted(response.get_json()['matched_keywords']['technical_skills']), expected)


if __name__ == "__main__":
    unittest.main()
