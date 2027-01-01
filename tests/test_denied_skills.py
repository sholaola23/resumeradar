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

    def test_no_experience_never_takes_away_a_qualification(self):
        lines = {"CSCS green card": "cscs", "CSCS card": "cscs", "PRINCE2 Practitioner": "prince2", "NEBOSH": "nebosh",
                 "ITIL Foundation": "itil", "PMP": "pmp", "ACCA": "acca", "BSc Nursing": "bsc", "MSc": "msc"}
        for line, term in lines.items():
            for mark in (" – ", " - ", " (", ": "):
                for rest in ("no previous experience", "no commercial experience", "no work experience yet",
                             "no practical experience", "no experience", "no experience in industry", "zero experience",
                             "no hands-on skills yet", "not yet employed", "not yet working in the field", "not yet used on site",
                             "not yet used in a role", "never used", "working towards my first role"):
                    with self.subTest(line=line + mark + rest):
                        self.assertIn(term, held(line + mark + rest))
        self.assertEqual(held("PRINCE2, Kubernetes – no experience") & {"prince2", "kubernetes"}, {"prince2"})
        for rest in ("none", "not yet", "not yet started", "working towards"):
            with self.subTest(rest=rest):
                self.assertFalse(held("PRINCE2, Kubernetes – " + rest) & {"prince2", "kubernetes"})
        for line in ("PRINCE2: no knowledge", "PRINCE2 – no expertise", "PRINCE2: limited knowledge",
                     "PRINCE2 no foundation certificate"):
            with self.subTest(line=line):
                self.assertNotIn("prince2", held(line))

    def test_not_yet_denies_a_qualification_only_when_it_says_so(self):
        lines = {"CSCS green card": "cscs", "CSCS card": "cscs", "PRINCE2 Practitioner": "prince2", "PRINCE2": "prince2",
                 "CIPD Level 5": "cipd", "ACCA": "acca", "BSc Computer Science": "bsc", "MSc": "msc"}
        about_work = ("started work", "started on site", "started my first job", "held a role", "held a site role", "completed a placement",
                      "completed a project", "finished probation", "passed my driving test", "gained site experience",
                      "awarded a contract", "received any work", "taken on staff", "booked on a job", "applied at work",
                      "been on site", "led a team", "a manager", "needed", "required", "practising", "teaching", "expired",
                      "used", "employed", "had a job in the field", "completed a training course for new staff")
        not_held = ("held", "begun", "issued", "issued by CITB", "been issued", "arrived", "complete", "complete, due 2027",
                    "booked", "booked the test", "sat the exam", "passed the final exam", "passed (retake in May)",
                    "received the certificate", "got it", "applied for", "in hand", "started the course", "started until January",
                    "passed all modules", "fully passed", "taken in June 2026")
        for line, term in lines.items():
            for mark in (" – ", " (", ": ", " "):
                for rest in about_work:
                    with self.subTest(line=line + mark + "not yet " + rest):
                        self.assertIn(term, held(line + mark + "not yet " + rest))
                for rest in not_held:
                    with self.subTest(line=line + mark + "not yet " + rest):
                        self.assertNotIn(term, held(line + mark + "not yet " + rest))
        for line in ("PRINCE2 – not held a role", "PRINCE2, SQL – not yet held a role", "PRINCE2 Foundation – not yet a certified practitioner"):
            with self.subTest(line=line):
                self.assertIn("prince2", held(line))
        for line in ("I have a degree but have not yet travelled", "Degree holder who has not yet decided",
                     "Degree in law and not yet settled", "Degree in law with PRINCE2 not yet passed",
                     "Degree – not yet relocated"):
            with self.subTest(line=line):
                self.assertIn("degree", held(line))
        for line in ("Degree – not completed due to illness", "Degree – not yet completed because of illness"):
            with self.subTest(line=line):
                self.assertNotIn("degree", held(line))
        for line in ("PRINCE2, SQL – not yet held", "PRINCE2 – not yet a qualified practitioner", "PRINCE2 – not held"):
            with self.subTest(line=line):
                self.assertFalse(held(line) & {"prince2", "sql"})

    def test_working_towards_a_qualification_takes_only_its_name(self):
        for line, missing, kept in (
                ("Working towards qualification with CIPD, Excel, customer service", "cipd", {"excel", "customer service"}),
                ("Working towards certification in PRINCE2, Python and SQL", "prince2", {"python", "sql"}),
                ("Working towards certification in PRINCE2 and ITIL, Python", "itil", {"python"}),
                ("Working towards my exams with ACCA, BSc held", "acca", {"bsc"})):
            with self.subTest(line=line):
                self.assertNotIn(missing, held(line))
                self.assertTrue(kept <= held(line))

    def test_a_degree_stays_while_a_professional_exam_is_open(self):
        for rest in ("working towards the final ACCA exams", "working towards my exams with ACCA",
                     "working towards accreditation with CIMA", "not yet passed my APC"):
            with self.subTest(rest=rest):
                self.assertIn("bsc", held("BSc Accounting – " + rest))
                self.assertFalse(held("BSc Accounting – " + rest) & {"acca", "cima"})

    def test_no_experience_does_not_take_away_a_degree(self):
        for line in ("BSc Computer Science – no commercial experience yet",
                     "Bachelor's degree in Computer Science (no commercial experience yet)",
                     "BSc Computer Science – no certifications", "BSc Computer Science – not yet qualified (3 papers left)",
                     "BSc Computer Science – no professional qualifications yet"):
            with self.subTest(line=line):
                self.assertIn("computer science", held(line))
        for line in ("MSc Data Science – not yet completed", "MSc, PRINCE2: none", "PRINCE2, MSc – none", "MSc (not yet graduated)",
                     "MSc – not yet submitted",
                     "MSc – not yet completed the dissertation", "MSc – not yet passed the final year", "MSc: no qualification", "PRINCE2: no qualifications",
                     "MSc Data Science – working towards a distinction", "MSc Data Science – working towards completion in 2027",
                     "PRINCE2 – no certificates", "PRINCE2 – no practitioner certificate", "PRINCE2 – no certification in this",
                     "PRINCE2 – working towards certification in June"):
            with self.subTest(line=line):
                self.assertFalse(held(line) & {"msc", "prince2"})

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
        denials += [("cscs", "CSCS" + rest) for rest in (
            ": none", " card: none", " – not held", ": no certification", ": working towards")]
        denials += [("prince2", "PRINCE2: not yet certified")]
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
                 "CIPD: working towards a new module": "cipd", "PRINCE2 – not yet booked": "prince2", "CSCS card – not yet held": "cscs",
                 "CSCS card – not yet applied for": "cscs",
                 "PRINCE2 – not yet enrolled": "prince2", "PRINCE2 – not yet fully completed": "prince2",
                 "MSc – working towards a merit in 2027": "msc", "BSc – working towards a first class degree": "bsc",
                 "Advanced networking – not yet used": "networking", "PRINCE2 – not yet started": "prince2",
                 "ACCA – working towards exams with Kaplan": "acca", "ACCA – working towards the final": "acca",
                 "CIPD Level 5 – not yet completed": "cipd", "CSCS test – not yet passed": "cscs", "CSCS: no cards": "cscs", "CSCS card: not yet a holder": "cscs",
                 "CSCS card – working towards my green card": "cscs", "NEBOSH – not yet a member": "nebosh"}
        for line, term in lines.items():
            with self.subTest(line=line):
                self.assertNotIn(term, held(line))

    def test_a_held_card_or_certificate_counts(self):
        lines = {"CSCS gold card": "cscs", "CSCS gold card: valid to 2027": "cscs", "CSCS gold card, no points": "cscs",
                 "PRINCE2 – no experience with MSP": "prince2", "PRINCE2 – no certification in MSP": "prince2",
                 "BSc Computer Science – working towards a career in data": "bsc", "BSc: working towards a promotion": "bsc",
                 "CSCS card | Working towards a site manager role": "cscs", "CSCS card\nNot qualified to drive": "cscs",
                 "CSCS card: not qualified for scaffolding": "cscs", "PRINCE2\nNot registered with an agency": "prince2",
                 "CSCS card (no licence points)": "cscs", "CSCS card – no other cards": "cscs",
                 # Working towards the next stage means holding this one.
                 "CSCS card (working towards gold card)": "cscs", "CSCS green card: working towards blue card": "cscs",
                 "CSCS labourer card – working towards skilled worker card": "cscs",
                 "PRINCE2 Foundation – working towards Practitioner": "prince2", "CIPD – not yet chartered": "cipd",
                 "PRINCE2 Foundation: working towards Practitioner": "prince2",
                 "CIPD Level 3 – working towards Level 5": "cipd", "CIPD Level 5: working towards Level 7": "cipd",
                 "ACCA part qualified – working towards chartered status": "acca",
                 "PRINCE2 Foundation – no practitioner certificate": "prince2",
                 "CSCS card – not yet qualified to drive": "cscs", "PRINCE2 – not yet certified in MSP": "prince2",
                 "BSc, Kubernetes: limited": "bsc",
                 "CCNA – not yet CCNP": "ccna", "CCNA: working towards CCNP": "ccna",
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
