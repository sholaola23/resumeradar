"""Dates are not phone numbers, lines holding only spaces are blank lines, and a
line starting with any action verb is a bullet (issue #220, points 6 to 8)."""
import os
import time
import unittest
from unittest.mock import patch

with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    import app as product

from backend import keyword_engine as engine
from backend import resume_parser as parser


def held(line):
    found = engine.extract_keywords_from_text("Engineer, Example Ltd, 2019 to 2024\n" + line)
    return set().union(*found.values())


class PhoneNumberTests(unittest.TestCase):
    def _phone(self, text):
        return engine.analyze_ats_formatting(text)["has_contact_info"]["phone"]

    def test_dates_and_rules_are_not_phone_numbers(self):
        for text in ("Analyst, 2019 - 2023", "2019 - 2023\n2015 - 2018", "2021\n2020\n2019", "01-2019 - 03-2023",
                     "----------", "(          )", "2019-2023 2015-2018 12", "2019 - 2023\n100 people", "01-02-2019 - 03-04-2023",
                     "2019 - 20\n2020 - 21\n2021 - 22\n2022 - 23", "05 2019 - 08 2021\n01 2017 - 04 2019", "Page 3\n----------"):
            with self.subTest(text=text):
                self.assertFalse(self._phone(text))

    def test_a_number_cut_by_other_marks_counts(self):
        for number in ("030 / 123 45 67", "0475 / 12 34 56", "02/123 45 67", "+44 (0) 7700.900.123", "+1 (202) 555.0123",
                       "(202) 555\u20130123", "0113 \u2013 496 0000", "9123 2034"):
            for cv in ("Sam Taylor\nLeeds\n{}\nProfile", "Tel: {}\n\nProfile", "12 May 1990\n{}\n2019 - 2023\n"):
                with self.subTest(number=number, cv=cv):
                    self.assertTrue(self._phone(parser.clean_text(cv.format(number))))

    def test_a_number_with_any_marks_is_read_whole(self):
        for number in ("07700.900.123", "202.555.0123", "06.12.34.56.78", "0161 \u2013 496 2019", "0171/1234567",
                       "+33 6.12.34.56.78", "(0161) \u2013 496 2019", "0602 \u2013 381 2082", "02/12 34 56 78"):
            for dates in ("2019 - 2023", "2019 \u2013 2023", "01/2019 \u2013 03/2023", ""):
                with self.subTest(number=number, dates=dates):
                    cv = f"Sam Taylor\nLeeds\n{number}\nEXPERIENCE\nAnalyst, Example Ltd, {dates}\nManaged 12 people"
                    self.assertTrue(self._phone(parser.clean_text(cv)))

    def test_dates_times_and_money_with_any_marks(self):
        for text in ("01/2019 \u2013 03/2023", "01.02.19 \u2013 03.04.23", "2019-01-02 \u2013 2023-03-04", "01/19 \u2013 03/23 2 years",
                     "05 2019 \u2013 08 2021", "01/02/2019 \u2013 03/04/2023", "09.30 \u2013 17.30 7 days a week", "1.200.000 EUR",
                     "2019/20 \u2013 2020/21", "Version 10.0.0.1", "01/2019\n03/2020\n05/2021", "01.02.2019 01.02.2020",
                     "05.11.1992-03.09.1997 37.5 hours", "Analyst 03/2011 37.5 hours", "Analyst 05-02-16 Leeds",
                     "Salary £25,000\n2019 - 2023", "Salary £25,000\n03 2026 - 05 2026"):
            with self.subTest(text=text):
                self.assertFalse(self._phone(text))

    def test_phone_numbers_count(self):
        for text in ("07700 900123", "+44 7700 900123", "+44 (0)20 7946 0000", "(020) 7946 0000", "07700-900-123",
                     "+65 9123 4567", "12 34 56 78", "+45 20 12 19 90", "+45 2012 1990", "2019 - 2023\n07700 900123",
                     "07700900123", "+44 7700\n900123", "020 2012-1990", "(020) 1999-2000", "0161 496 2000-2010",
                     "Date of birth: 12 May 1990\n06 12 34 56 78", "06 12 34 56 78\n2021 to 2023 Engineer",
                     "2019 - 2023\n20-12-19-90"):
            with self.subTest(text=text):
                self.assertTrue(self._phone(text))


class LayoutTests(unittest.TestCase):
    def test_lines_holding_only_a_space_are_blank_lines(self):
        for gap in ("\n\n", "\n \n", "\n \n \n \n \n", "\n\t\n\u00a0\n \n \n", "\n\n\n\n\n"):
            with self.subTest(gap=gap):
                text = parser.clean_text("Education" + gap + "BA, History")
                self.assertEqual(text, "Education\n\nBA, History")
                self.assertIn("bachelor", held(text))

    def test_a_gap_does_not_change_the_score(self):
        job = ("We are hiring an engineer. You must have Kubernetes, Docker, Python and project management "
               "experience. A CSCS card and a degree are essential.")
        for gap in ("\n", "\n\n", "\n \n \n \n \n"):  # the last one scored 24.2 before
            with self.subTest(gap=gap):
                text = parser.clean_text("Engineer, Example Ltd\nPython\nEducation" + gap + "BA, History")
                found = engine.calculate_match(engine.extract_keywords_from_text(text),
                                               engine.extract_keywords_from_text(job, strict=True))
                self.assertEqual(found['overall_score'], 30.3)

    def test_lines_starting_with_any_action_verb_count_as_bullets(self):
        for verb in sorted(engine.ACTION_VERBS):
            with self.subTest(verb=verb):
                result = engine.check_bullet_quantification(verb.capitalize() + " costs by 20% in a year")
                self.assertEqual((result["total_bullets"], result["quantified_count"]), (1, 1))

    def test_care_achievements_are_bullets(self):
        for line in ("Managed care plans for 30 clients", "Supported employment for 12 members"):
            with self.subTest(line=line):
                self.assertEqual(engine.check_bullet_quantification(line)["total_bullets"], 1)

    def test_an_achievement_that_names_a_product_is_a_bullet(self):
        for line in ("Managed Kubernetes clusters for 30 clients", "Supported NHS and council staff with IT faults",
                     "MANAGED a team of 12 employees", "Managed Service-level agreements for 5 clients"):
            with self.subTest(line=line):
                self.assertEqual(engine.check_bullet_quantification(line)["total_bullets"], 1)

    def test_lower_case_lines(self):
        long = ("developed a booking site used by 300 customers every month\n"
                "led a team of 12 employees across three shops in Leeds\n"
                "improved stock accuracy by 20% in the main warehouse")
        title = "Senior Developer, Example Software Ltd, Leeds, 2019 to 2023\n"
        for text in (long, title + long, long.replace("\n", "\n\u2022\n")):
            with self.subTest(text=text):
                self.assertEqual(engine.check_bullet_quantification(text)["quantified_count"], 3)
        for wrapped in ("Experienced shop manager who has\nmanaged 12 employees and\nsupported 200 customers a day",
                        "managed the depot rota and stock"):
            with self.subTest(text=wrapped):
                self.assertEqual(engine.check_bullet_quantification(wrapped)["total_bullets"], 0)

    def test_job_titles_and_longer_words_are_not_bullets(self):
        for line in ("Supported Living Worker, Example Care", "Managed Services Engineer, Example Ltd",
                     "Managed Care Nurse, Example Ltd", "Supported Employment Officer, Example Ltd",
                     "MANAGED CARE NURSE, EXAMPLE LTD", "SUPPORTED EMPLOYMENT OFFICER", "Supported living worker, Example Care",
                     "Supported Learning Assistant, Leeds College", "Supported Lodgings Officer, Council",
                     "Managed Print Engineer, Example Ltd", "Managed Accounts Director \u2013 Example Ltd",
                     "Ledger clerk at Example Ltd, Leeds"):
            with self.subTest(line=line):
                self.assertEqual(engine.check_bullet_quantification(line)["total_bullets"], 0)


class LongTextTests(unittest.TestCase):
    def test_long_runs_are_read_quickly(self):
        for unit in ("2019 - 2023 ", "2019 ", "1 ", "+", "(", "-", "+1 - ", " ", "\n", "\n ", "Managed ", "Managed\n", "Managed And ", "supported  and  "):
            text = unit * (49_000 // len(unit))
            with self.subTest(unit=unit):
                started = time.time()
                parser.clean_text(text + "x")
                engine._has_phone_number(text)
                engine.check_bullet_quantification(text)
                self.assertLess(time.time() - started, 5)  # takes well under 1 second


class ScanRouteTests(unittest.TestCase):
    JOB = "We need an engineer with Python and a bachelor degree to join our friendly team in Leeds. " * 2
    CV = ("Sam Taylor\nLeeds\nsam@example.com\nProfile\nEngineer building tools for shops.\n"
          "Experience\nEngineer, Example Ltd, 2019 - 2023\nManaged care plans for 30 clients.\n"
          "Reduced waste in the main warehouse.\nSkills\nPython\nEducation\n \n \n \n \nBA, History\n")

    def scan(self, cv):
        product.app.config['TESTING'] = True
        product.limiter.enabled = False
        self.addCleanup(setattr, product.limiter, 'enabled', True)
        with patch.object(product, 'get_ai_suggestions', return_value={"summary": "ok"}):
            response = product.app.test_client().post(
                '/api/scan', data={'resume_text': cv, 'job_description': self.JOB})
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def test_the_whole_scan_reads_all_three(self):
        result = self.scan(self.CV)
        self.assertFalse(result['ats_formatting']['has_contact_info']['phone'])
        self.assertIn('bachelor', result['matched_keywords']['education'])
        results = next(item for item in result['recruiter_tips']['checklist'] if item['label'] == "Measurable results")
        self.assertEqual(results['detail'], "1/2 bullets include metrics")
        with_phone = self.scan(self.CV + "07700 900123\n")
        self.assertTrue(with_phone['ats_formatting']['has_contact_info']['phone'])
        self.assertEqual(with_phone['match_score'], result['match_score'])


if __name__ == "__main__":
    unittest.main()
