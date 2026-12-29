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
                     "Kubernetes: limited commercial experience", "Kubernetes: minimal use", "Docker, Kubernetes – none",
                     "Docker and Kubernetes – no experience", "Kubernetes – \nno experience"):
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
        self.assertEqual(held("Python – working towards PRINCE2") & {"python", "prince2"}, {"python"})

    def test_a_small_number_or_budget_is_an_achievement(self):
        for line, term in (("Kubernetes: minimal downtime across 40 releases", "kubernetes"),
                           ("Project management: limited budget of £5k", "project management"),
                           ("Excel: limited knowledge of macros", "excel"),
                           ("Teamwork: working towards shared goals", "teamwork"),
                           ("Health and safety: none of my sites had an incident", "health and safety")):
            with self.subTest(line=line):
                self.assertIn(term, held(line))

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


class DeniedQualificationTests(unittest.TestCase):
    def test_a_denied_card_or_certificate_does_not_count(self):
        lines = {"CSCS gold card: none": "cscs", "CSCS gold card – none": "cscs", "CSCS card - not yet": "cscs",
                 "CSCS skilled worker card: no": "cscs", "CSCS green card – working towards": "cscs",
                 "CSCS: none": "cscs", "CSCS – not held": "cscs", "ECS gold card: none": "ecs card",
                 "ECS/CSCS gold card: none": "cscs", "PRINCE2 – no certification": "prince2",
                 "PRINCE2 – not yet certified": "prince2", "PRINCE2 certification: none": "prince2",
                 "PRINCE2 – working towards the practitioner exam": "prince2", "MSc – working towards": "msc",
                 "MSc Data Science – working towards": "msc", "PRINCE2 Practitioner: none": "prince2",
                 "ITIL v4 – none": "itil", "CCNA – not yet taken": "ccna", "CCNA – not yet passed": "ccna",
                 "PRINCE2: working towards certification": "prince2", "PRINCE2 – working towards foundation": "prince2",
                 "ACCA: working towards final papers": "acca", "CIPD – working towards membership": "cipd",
                 "CIPD: working towards a new module": "cipd", "PRINCE2 – not yet booked": "prince2"}
        for line, term in lines.items():
            with self.subTest(line=line):
                self.assertNotIn(term, held(line))

    def test_a_held_card_or_certificate_counts(self):
        lines = {"CSCS gold card": "cscs", "CSCS gold card: valid to 2027": "cscs", "CSCS gold card, no points": "cscs",
                 "PRINCE2 – no experience with MSP": "prince2", "PRINCE2 – no certification in MSP": "prince2",
                 "BSc Computer Science – working towards a career in data": "bsc", "BSc: working towards a promotion": "bsc",
                 "CSCS card | Working towards a site manager role": "cscs", "CSCS card\nNot qualified to drive": "cscs",
                 "CSCS card: not qualified for scaffolding": "cscs", "PRINCE2\nNot registered with an agency": "prince2",
                 "CSCS card (no licence points)": "cscs",
                 "CSCS gold card\nNone of my sites had an accident": "cscs"}
        for line, term in lines.items():
            with self.subTest(line=line):
                self.assertIn(term, held(line))


class DeniedAdviceTests(unittest.TestCase):
    MISSING = {"missing_keywords": {"technical_skills": ["compliance"]}}

    def test_a_denied_phrase_is_not_offered_as_evidence(self):
        for line in ("Health and safety: none", "Health and safety – no experience", "Health and safety (none)",
                     "Health and safety, COSHH: none", "Food hygiene and safeguarding – not yet"):
            with self.subTest(line=line):
                self.assertEqual(find_bridges(START + line, self.MISSING), [])

    def test_a_real_phrase_is_still_offered(self):
        for line in ("Health and safety: none of my sites had an incident", "Health and safety - no accidents in 6 years",
                     "Health and safety: none\nRan COSHH checks every week"):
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
                              "python: limited", "python: working towards", "python – not yet used", "health and safety:")]
        for text in lists + gaps:
            with self.subTest(text=text[:30], end=text[-12:]):
                started = time.time()
                engine._positive_evidence(text)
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

    def test_job_titles_and_longer_words_are_not_bullets(self):
        for line in ("Supported Living Worker, Example Care", "Managed Services Engineer, Example Ltd",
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
