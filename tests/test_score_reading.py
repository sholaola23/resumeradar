"""Skills and degrees the score used to read wrongly (#207, #208, #205).

A lower degree met a higher requirement, English skills written against
Chinese or Japanese text were missed, and so was a skill split over two lines.
Every CV and job ad here is made up.
"""
import random
import unittest

from backend import keyword_engine as engine

SKILLS = ('technical_skills', 'soft_skills', 'certifications', 'education')


def score(cv, jd):
    return engine.calculate_match(engine.extract_keywords_from_text(cv),
                                  engine.extract_keywords_from_text(jd, strict=True))


def terms(result, key):
    return {term for category in SKILLS for term in result[key].get(category, [])}


def cv_with(qualification):
    return f'Education\n{qualification}, Example University, 2019\nSkills: SQL, Python'


def ad_for(qualification):
    return f'We need SQL, Python and {qualification}.'


class DegreeLevels(unittest.TestCase):
    ADS = {'degree': 'a degree', 'bachelor': "a bachelor's degree", 'master': "a master's degree",
           'mba': 'an MBA', 'phd': 'a PhD'}
    HELD = {
        'BSc Mathematics': {'degree', 'bachelor'},
        'B.Sc. Mathematics': {'degree', 'bachelor'},
        'BA (Hons) History': {'degree', 'bachelor'},
        'Degree in Mathematics': {'degree', 'bachelor'},
        'MSc Statistics': {'degree', 'bachelor', 'master'},
        'BSc and postgraduate degree in Law': {'degree', 'bachelor', 'master'},
        'MBA': {'degree', 'bachelor', 'master', 'mba'},
        'Master of Business Administration': {'degree', 'bachelor', 'master', 'mba'},
        'PhD Physics': {'degree', 'bachelor', 'master', 'phd'},
        'Ph.D. in Physics': {'degree', 'bachelor', 'master', 'phd'},
        'Diploma in Baking': set(),
    }

    def test_each_degree_meets_its_own_level_and_below(self):
        for held, meets in self.HELD.items():
            for level, wording in self.ADS.items():
                with self.subTest(cv=held, ad=wording):
                    result = score(cv_with(held), ad_for(wording))
                    key = 'matched_keywords' if level in meets else 'missing_keywords'
                    self.assertIn(level, result[key]['education'])

    def test_a_higher_requirement_lowers_the_score(self):
        cv = cv_with('BSc Mathematics')
        self.assertEqual([score(cv, ad_for(wording))['overall_score'] for wording in self.ADS.values()],
                         [100.0, 100.0, 90.0, 88.9, 88.9])

    def test_other_spellings_ask_for_the_same_level(self):
        for wording, term in (('a Ph.D.', 'phd'), ('a DPhil', 'phd'), ('an M.Sc.', 'msc'),
                              ('an M.B.A.', 'mba'), ('a postgraduate degree', 'master')):
            with self.subTest(wording=wording):
                self.assertIn(term, score(cv_with('BSc Mathematics'), ad_for(wording))['missing_keywords']['education'])

    def test_a_choice_that_includes_the_degree_held_is_met(self):
        for wording in ("a bachelor's or master's degree", "a Bachelor's degree or a Master's degree",
                        "a BSc with 5 years' experience, or an MSc", 'a BS/MS', 'a BS, MS or PhD in Biology',
                        "a bachelor's degree, master's degree or PhD", 'a degree or MBA', 'a B.Sc. (Hons) or M.Sc.',
                        "an undergraduate or master's degree", "an undergraduate or master's qualification", 'an undergraduate or postgraduate degree'):
            with self.subTest(wording=wording):
                result = score(cv_with('BSc Mathematics'), ad_for(wording))
                self.assertEqual(terms(result, 'missing_keywords'), set())

    def test_other_ways_of_offering_a_choice(self):
        """Found by QA: each of these told a BSc holder a higher degree was missing."""
        for wording in ('BSc (or MSc)', "Bachelor's (or Master's) degree", "Bachelor's and/or Master's degree",
                        'Bachelor of Science or Master of Science', 'BS, MS, or PhD in Biology', 'Degree in Biology (BSc, MSc, PhD)',
                        "Bachelor's (BSc) or Master's (MSc) degree", "Bachelor's degree or equivalent, or a Master's degree",
                        'BSc 2:1 or MSc', "Bachelor's degree\nor Master's degree", "Bachelor's degree in Biology\nor Master's degree",
                        'one of: BSc, MSc, PhD', 'a BSc or higher (MSc, PhD)', 'a BSc, HND or MSc', 'degree level (BSc, BA, MSc)', 'an undergraduate or postgraduate degree (MSc or PhD)',
                        "a Bachelor's degree required, or Master's degree", 'a BSc in Biology / MSc in Biology',
                        "a Bachelor's degree + 5 years experience or Master's + 3 years"):
            with self.subTest(wording=wording):
                missing = terms(score(cv_with('BSc Biology'), ad_for(wording)), 'missing_keywords')
                self.assertEqual(missing & engine.EDUCATION_LEVELS, set())

    def test_a_wish_for_a_higher_degree_is_not_a_choice(self):
        for wording, missing in (("a Bachelor's degree (Master's a plus)", {'master'}), ('a BSc and an MSc', {'msc'}),
                                 ('a BSc or equivalent, MSc desirable', {'msc'}), ("a bachelor's or above. PhD needed", {'phd'}),
                                 ("a Bachelor's degree (Master's or PhD preferred)", {'master', 'phd'}),
                                 ('an advanced degree (MSc or PhD) in Biology', {'msc', 'phd'}), ('a higher degree (MSc or PhD)', {'msc', 'phd'}),
                                 ("a graduate degree (Master's or PhD)", {'master', 'phd'}),
                                 ("a postgraduate degree (Master's or PhD)", {'master', 'phd'}),
                                 ('BSc/BA, MSc required', {'msc'}), ('BSc or HND, MSc desirable', {'msc'}), ('BSc or MSc (PhD preferred)', {'phd'}),
                                 ("Bachelor's or Master's degree (PhD preferred)", {'phd'}), ('BSc or equivalent (MSc preferred)', {'msc'}),
                                 ('BSc or above (MSc preferred)', {'msc'})):
            with self.subTest(wording=wording):
                found = terms(score(cv_with('BSc Biology'), ad_for(wording)), 'missing_keywords')
                self.assertEqual(found, missing)

    def test_higher_degrees_by_other_names(self):
        for held in ('MSN', 'MFA', 'MFA Fine Art', 'MPA', 'MPP', 'MCom', 'MCA', 'MDes', 'MBiochem', 'LLM', 'MA - Journalism',
                     'Master of Applied Science', 'Master of Teaching', 'Master of Design', 'Master of Accounting', 'M. Sc. Finance'):
            with self.subTest(held=held):
                cv = f'Education\n{held}, University of Leeds, 2021\nBSc Biology, University of Leeds, 2019\nSkills: SQL, Python'
                self.assertEqual(terms(score(cv, ad_for("a master's degree")), 'missing_keywords'), set())
        for held in ('Doctor of Education', 'Doctor of Business Administration', 'DBA', 'Ed.D.'):
            with self.subTest(held=held):
                cv = f'Education\n{held}, University of Leeds, 2021\nMSc Biology, University of Leeds, 2019\nSkills: SQL, Python'
                self.assertEqual(terms(score(cv, ad_for('a PhD')), 'missing_keywords'), set())

    MASTERS = ('MFA', 'MFA Fine Art', 'MPA', 'MPP', 'MCA', 'MSN', 'MHA', 'LLM', 'LLM Commercial Law', 'MA', 'MA Fine Art', 'MA Nutrition',
               'MA Social Work', 'MA - Journalism', 'MS Physics', 'MS Nutrition', 'MSc Physics', 'MCom', 'MDes', 'MPH', 'MEng Civil',
               'Master of Public Administration (MPA)', 'PGDM')
    DOCTORATES = ('DBA', 'EdD', 'Doctor of Education', 'DPhil', 'Ph.D.', 'PsyD')
    LAYOUTS = (
        'Education\n{}, University of Leeds, 2021\nBSc Biology, University of Leeds, 2018',
        'Education\n{}\nUniversity of Leeds, 2021\nBSc Biology\nUniversity of Leeds, 2018',
        'Education\nUniversity of Leeds\n{}, 2021\nUniversity of Leeds\nBSc Biology, 2018',
        'Education\n{}, 2021\nBSc Biology, 2018',
        'EDUCATION\n{} | University of Leeds | 2021\nBSc Biology | University of Leeds | 2018',
        'Education and Training\n{}, University of Leeds, 2021\nBSc Biology, University of Leeds, 2018',
        'Education\n2021 {}, University of Leeds\n2018 BSc Biology, University of Leeds',
        'Education\n2019 - 2021  {}, University of Leeds\n2015 - 2018  BSc Biology',
        'Education\nSep 2019 – Jul 2021: {}, University of Leeds\nBSc Biology',
        'Education\nUniversity of Leeds, {}, 2021\nUniversity of Leeds, BSc Biology, 2018',
        'Qualifications\nUniversity of Leeds – {} (2021)\nUniversity of Leeds – BSc Biology (2018)',
        'Education\n• {}, University of Leeds (2021)\n• BSc Biology, University of Leeds (2018)',
        'Education\n2021 | University of Leeds | {}\n2018 | University of Leeds | BSc Biology',
        'Education: {}, 2021; BSc Biology, 2018',
        'Education & Qualifications:\n{}\nBSc Biology',
        '{}, University of Leeds, 2021\nBSc Biology, 2018')

    def test_every_higher_degree_in_every_ordinary_layout(self):
        for level, held in ((ad_for("a master's degree"), self.MASTERS), (ad_for('a PhD'), self.DOCTORATES)):
            for layout in self.LAYOUTS:
                for degree in held:
                    with self.subTest(layout=layout, degree=degree):
                        cv = 'Alex Example\n' + layout.format(degree) + '\nSkills\nSQL, Python'
                        self.assertEqual(terms(score(cv, level), 'missing_keywords'), set())

    def test_letters_that_may_be_a_degree_get_the_benefit_of_the_doubt(self):
        """Found by QA over three rounds: no reading of the layout got all of these right."""
        for line in ('MS Project Management, Northeastern University, 2021', 'MA Project Management, University of Leeds, 2021',
                     'MSN, Family Nurse Specialist, University of Leeds', 'MPA, Center for Public Policy, University of Leeds',
                     'MHA, Health Services, University of Leeds', 'MA — University of Leeds — 2021', 'University of Leeds MA 2021',
                     'MS Access and Inclusion, University of Leeds', 'MS Office Management, University of Leeds', 'MA HRM', 'M.F.A.', 'M. A. English',
                     "Awards: Dean's list\nMFA, University of York, 2021", 'Projects: river survey\nLLM, University of York, 2021', 'mfa, university of york'):
            for heading in ('Education', 'Education and Awards', 'Education Details', 'Graduate Education', 'Academic Profile', 'Skills'):
                with self.subTest(line=line, heading=heading):
                    cv = f'Experience\nAnalyst, Example Ltd\n{heading}\nBSc Biology, University of Leeds, 2018\n{line}\nSkills\nSQL, Python'
                    self.assertEqual(terms(score(cv, ad_for("a master's degree")), 'missing_keywords'), set())

    # Titles, letters and languages on no list of ours, so the rule has to be general.
    OTHER_MASTERS = ('Master of Project Management', 'Master of Creative Writing', 'Master of Osteopathy', 'MASTER OF GLOBAL AFFAIRS', 'Masters (Law)',
                     'Masters in Real Estate', 'Master Data Science', 'MSE', 'MSME', 'MAT', 'MLS', 'MIS', 'MHS', 'MSPH', 'MTeach', 'MSocSc', 'MASc', 'MVSc',
                     'MLArch', 'MSEd', 'MXY', 'M.S.E.', 'MA_History', 'MA(Ed)', 'MSc Student Affairs', 'MA Student Affairs', 'MA (Oxon)', 'EMBA',
                     'Máster en Derecho', 'Magister Artium', 'Laurea Magistrale', '计算机科学硕士', 'Integrated Masters',
                     'M Sc', 'M.Sc Physics', 'M. Ed.', 'mph', 'msci', 'ma history', 'ScM', 'Ed.M.', 'MSc-Physics', 'Level 7 qualification', 'Grad degree', 'Mastère', 'Dipl.-Ing.')
    OTHER_DOCTORATES = ('Doctor of Nursing Practice', 'Doctor of Medicine', 'Doctor of Public Health', 'Juris Doctor', 'Doctor in Law', 'DOCTOR OF PHARMACY',
                        'DHSc', 'DVetMed', 'DMus', 'DrPH', 'PharmD', 'J.D.', 'Doktor der Philosophie', 'Doctorado en Derecho', '法学博士',
                        'Ph D', 'D Phil', 'Ed. D.', 'PSYD', 'D.Sc', 'Dr. rer. nat.', 'Dr.-Ing.', 'Doctoral Studies', 'Habilitation')
    HEADINGS = ('Education', 'Learning', 'LEARNING', 'Learning:', 'My Learning', 'Continuous Learning', 'Lifelong Learning', 'Education and Learning',
                'Learning\n', 'Studying', 'Qualifications', 'Skills')

    def test_a_higher_degree_is_missing_only_when_nothing_could_be_one(self):
        for wanted, held in ((ad_for("a master's degree"), self.OTHER_MASTERS + self.MASTERS), (ad_for('a PhD'), self.OTHER_DOCTORATES + self.DOCTORATES),
                             (ad_for('an MBA'), ('MBA', 'EMBA', 'M.B.A.', 'Global MBA', 'Master of Business'))):
            for heading in self.HEADINGS:
                for degree in held:
                    with self.subTest(heading=heading, degree=degree):
                        cv = f'SQL, Python\n{heading}\n{degree}, University of Leeds, 2021\nBSc Biology, University of Leeds, 2018'
                        self.assertEqual(terms(score(cv, wanted), 'missing_keywords'), set())

    def test_learning_as_a_heading_is_not_a_plan(self):
        for heading in self.HEADINGS:
            for held in ('MSc Physics', 'MEng Civil Engineering', 'M.B.A.', 'MBA'):
                with self.subTest(heading=heading, held=held):
                    self.assertEqual(terms(score(f'SQL, Python\n{heading}\n{held}, University of Leeds, 2021', ad_for("a master's degree")),
                                           'missing_keywords'), set())
        for text in ('Currently studying\nMSc Physics', 'I am studying\nMSc Physics'):
            self.assertEqual(engine.extract_keywords_from_text(text)['education'], set())
        self.assertNotIn('python', engine.extract_keywords_from_text('SQL\nLearning\nPython')['technical_skills'])

    def test_studying_for_a_certificate_reads_as_before(self):
        """Only a degree still being studied for is left out."""
        for text, term in (('Currently studying for OSCP.', 'oscp'), ('- Studying for CCNA, exam booked for next spring.', 'ccna')):
            self.assertIn(term, engine.extract_keywords_from_text(text)['certifications'])
        for text in ('Studying for an MSc', 'Studying for a degree in Biology', 'Currently studying for my BSc'):
            self.assertEqual(engine.extract_keywords_from_text(text)['education'], set())

    def test_examples_of_a_first_degree_are_not_a_second_requirement(self):
        for jd in ('Degree or diploma in social work (BA, MA or DipSW)', 'Degree in social work (BA, MA or equivalent qualification)'):
            self.assertEqual(engine.extract_keywords_from_text(jd, strict=True)['education'], {'degree'})

    def test_letters_alone_never_prove_a_degree(self):
        for text in ('Rolled out MFA and SSO', 'Built LLM tools at a University', 'MFA, SSO, SQL', 'No DBA', 'Studying for an MFA',
                     'Education and Training\nMCA, Leeds College, 2021', 'Education\nMHA, Leeds College, 2021', 'DBA, Oracle University, 2020',
                     'Managed MSW collection contracts', 'Kept the fleet under the MPH limit', 'Hosted MPharm placements', 'Administrator for the MEd and EdD programmes',
                     'Promoted MPhil and MRes study', 'Sponsored a DPhil', 'Marketed the EMBA', 'Ran the Master of Social Work office', 'Admitted Doctor of Education candidates',
                     'Education\nMFA, University of Leeds, 2021', 'Master of Ceremonies at events', 'Boston College, MA Research Assistant'):
            with self.subTest(text=text):
                self.assertEqual(engine.extract_keywords_from_text(text)['education'], set())
                for wanted in ("a master's degree", "a bachelor's degree"):
                    self.assertTrue(terms(score(text + '\nSQL, Python', ad_for(wanted)), 'missing_keywords') & {'master', 'bachelor'})

    def test_no_doubt_without_the_letters(self):
        for rest in ('MS Office, MS Excel', 'MS Project, MS Teams', 'MS Dynamics 365', 'MS Project', 'MS Power BI', 'MS SQL Server', 'MS Visual Studio',
                     'Boston, MA 02139', 'Supervised MFA students', 'MFA (expected 2027)', '70 ms latency',
                     'MS-Office, MS-Word', 'Excel, MS OneNote', 'MS Exchange Server', 'MS Dynamics CRM', 'Taught MA English students', 'Supervised MA and MSc students',
                     'Studying for an MFA', 'Working towards an MPA', 'No MFA', 'I do not have an MA', 'Studying MA History',
                     'Master of Science, MSc (expected 2027)', "Master's degree, MSc Physics (expected 2027)"):
            with self.subTest(rest=rest):
                cv = 'Education\nBSc Biology\n' + rest + '\nSkills\nSQL, Python'
                self.assertEqual(terms(score(cv, ad_for("a master's degree")), 'missing_keywords'), {'master'})
        self.assertEqual(terms(score('BSc Biology, Baltimore, MD 21201\nSQL, Python', ad_for('a PhD')), 'missing_keywords'), {'phd'})

    def test_an_ordinary_first_degree_cv_is_told_what_is_missing(self):
        """The doubt must not grow until it hides every missing degree."""
        for name in ('Jane Example', 'John M Smith', 'M Patel', 'D Jones'):
            for line in ('Skills: SQL, MySQL, MongoDB, MATLAB, AWS, Docker', 'Skills: CRM, SEO, MS Office, MS Excel, GDPR', 'Reported to Dr Smith. Raised £2M in 2021',
                         'Referees: Alan Green, J Hall', 'Certificates: PMP, DBS checked', 'Scrum Master, May 2020 to March 2021'):
                cv = f'{name}\nEducation\nBSc Biology, University of Leeds, 2018\n{line}\nSQL, Python'
                for wanted, missing in (("a master's degree", 'master'), ('a PhD', 'phd'), ('an MBA', 'mba')):
                    with self.subTest(name=name, line=line, wanted=wanted):
                        self.assertEqual(terms(score(cv, ad_for(wanted)), 'missing_keywords'), {missing})

    def test_what_is_not_a_higher_degree_leaves_no_doubt(self):
        """Found by code review: plans, other people's degrees, everyday words, initials and common short names."""
        first = 'SQL, Python\nEducation\nBSc Biology, University of Leeds, 2018\n'
        for wanted, missing, lines in (
                ("a master's degree", 'master', ('MVC, MVP, MRI', 'MCIPD', 'MRICS', 'Referee: M.J. Smith', 'Enrolled on an MSc', "Not yet completed a master's",
                                                 'No PhD or MSc', 'A higher degree of accuracy', "Supported master's students")),
                ('a PhD', 'phd', ('DNS, DHCP, DBT', 'Date of Birth (DOB): 1 May 1990', 'Line manager D.J. Smith', 'Planning to study a PhD',
                                  "Doctor's receptionist", 'Supervised doctoral students')),
                ('an MBA', 'mba', ('MBTI, MBE', 'Files up to 500 MB', "Haven't done an MBA", 'Mastering business analysis'))):
            for line in lines:
                with self.subTest(line=line):
                    self.assertEqual(terms(score(first + line, ad_for(wanted)), 'missing_keywords'), {missing})

    def test_a_degree_still_being_studied_for_never_counts(self):
        for text in ('Currently studying Ph.D. Physics', 'Currently studying M.Sc. Physics', 'Learning: Ph.D. Physics', 'I have been studying\nMSc Physics',
                     'Also studying\nMSc Physics', 'Since 2025 studying\nPhD Physics', 'Led PhD student support'):
            with self.subTest(text=text):
                self.assertEqual(engine.extract_keywords_from_text(text)['education'], set())
        self.assertEqual(engine.extract_keywords_from_text('You will run MBA student services', strict=True)['education'], set())

    def test_doubt_in_text_from_word_and_beside_chinese(self):
        first = 'SQL, Python\nEducation\nBSc Biology, University of Leeds, 2018\n'
        for wanted, lines in (("a master's degree", ('M\u00a0Sc Physics', 'M\u2011Sc', '2020年获得MFA学位', '2020年获得MPH学位', 'ＭＦＡ Fine Art')),
                              ('a PhD', ('Ph\u00a0D Physics', '2020年获得DBA学位', 'ＤＢＡ'))):
            for line in lines:
                with self.subTest(line=line):
                    self.assertEqual(terms(score(first + line, ad_for(wanted)), 'missing_keywords'), set())

    def test_letters_for_a_masters_do_not_meet_a_doctorate(self):
        cv = 'Education\nMFA, University of Leeds\nBSc Biology\nSQL, Python'
        self.assertEqual(terms(score(cv, ad_for('a PhD')), 'missing_keywords'), {'phd'})

    def test_master_of_as_praise_is_not_a_degree(self):
        for jd in ('We want a master of marketing automation.', 'You are a master of technology.', 'Be a master of design systems.'):
            self.assertEqual(engine.extract_keywords_from_text(jd, strict=True)['education'], set())

    def test_other_peoples_degrees_over_a_line_break(self):
        for text in ('Mentored MSc\nstudents on projects', 'Taught undergraduate and Masters\nstudents', 'Supervised Ph.D.\nstudents'):
            self.assertEqual(engine.extract_keywords_from_text(text)['education'], set())

    def test_student_on_the_next_line_does_not_remove_a_degree(self):
        self.assertIn('bsc', engine.extract_keywords_from_text('Biology BSc\nStudent Ambassador, 2017 to 2019')['education'])
        for jd in ('Must have an MSc.\nStudents on placement are welcome.', 'Must have an MSc. Students on placement are welcome.'):
            self.assertIn('msc', engine.extract_keywords_from_text(jd, strict=True)['education'])

    def test_the_state_of_massachusetts_is_not_a_masters(self):
        for text in ('Boston University, MA  September 2018 - May 2020', 'Boston College, MA Research Assistant', 'Boston College, MA   May 2018',
                     'Boston University\nMA, USA', 'Thermo Fisher - MA Office', '• MA State Certified Nurse', 'Boston College, MA History Teacher'):
            with self.subTest(text=text):
                self.assertEqual(engine.extract_keywords_from_text(text)['education'], set())

    def test_a_finished_degree_beside_an_unfinished_one(self):
        for text, held in (('MSc Biology 2015, Ph.D. Physics (in progress)', {'msc'}), ('Studying for an MBA, BSc Biology 2019', {'bsc'}),
                           ('BSc Biology 2015, MSc Physics (in progress)', {'bsc'}), ('Studying MSc, BSc completed 2019', {'bsc'}),
                           ('Studying for an MSc 2027, BSc Biology 2015 - 2019', {'bsc'}), ('Studying for a BSc, MSc', set()),
                           ('MSc Biology 2015, PhD Physics 2025, in progress', {'msc'}), ('Studying for an MBA, MSc Finance 2024 - present', set()),
                           ('BSc Biology (2018), MSc Physics (expected 2027)', {'bsc'}), ('BSc Biology, MSc Physics (in progress)', {'bsc'}),
                           ('MSc Physics (in progress), BSc Biology', {'bsc'}), ('BSc, MSc (in progress)', set()),
                           ('Studying for an MBA, MSc Finance expected 2026', set()), ('Studying for an MBA, MSc started 2024', set()),
                           ('MBA, March 2024, in progress', set()), ('PhD Physics, March 2023, due to finish 2027', set())):
            with self.subTest(text=text):
                self.assertEqual(engine.extract_keywords_from_text(text)['education'], held)

    def test_separate_levels_are_not_a_choice(self):
        for wording, missing in (('a BSc. MSc or PhD preferred', {'msc', 'phd'}),
                                 ('a BSc in Maths or Physics, MSc preferred', {'msc'}),
                                 ("a bachelor's degree (master's preferred)", {'master'}),
                                 ("a bachelor's degree\nMaster's or PhD preferred", {'master', 'phd'}),
                                 ("a bachelor's degree, Master's or PhD preferred", {'master', 'phd'}),
                                 ("a bachelor's degree is required, PRINCE2 or a master's desirable", {'master'}),
                                 ('a degree and experience of Python or an MSc is desirable', {'msc'})):
            with self.subTest(wording=wording):
                result = score(cv_with('BSc Mathematics'), ad_for(wording))
                self.assertEqual(terms(result, 'missing_keywords') & {'msc', 'phd', 'master'}, missing)

    def test_other_peoples_degrees_and_plans_do_not_count(self):
        self.assertEqual(score('SQL', 'Supervise PhD students. SQL, Python.')['missing_keywords'].get('education', []), [])
        for text in ('Supervised PhD students.', 'Studying for a PhD.', 'I do not have a Ph.D.',
                     'Supervised Ph.D. students.', 'Taught M.Sc. students.', 'No DPhil.', 'No MPhil.', 'Working towards an MRes.',
                     'Studying MPhil', 'Ph.D. Physics (in progress, due 2027)', 'M.Sc. Data Science, expected 2027', 'No MEd',
                     'Built LLM law search.', 'Limited to 70 MPH', 'Tracked the MSCI World index.', 'Put an LLM in production.', 'LLM tools for law firms.'):
            with self.subTest(text=text):
                self.assertEqual(engine.extract_keywords_from_text(text)['education'], set())

    def test_a_state_code_is_not_a_masters(self):
        self.assertEqual(engine.extract_keywords_from_text('Boston, MA, BSc Physics')['education'], {'bsc'})
        self.assertNotIn('master', engine.extract_keywords_from_text('Boston, MA, PhD or BSc needed', strict=True)['education'])

    def test_an_undergraduate_option_stays_in_the_lists(self):
        for held in ('BSc Mathematics', 'MSc Statistics'):
            result = score(cv_with(held), ad_for("an undergraduate or master's qualification"))
            self.assertEqual(len(result['matched_keywords']['education']), 1)

    def test_the_reason_names_the_degree_on_the_cv(self):
        cv, jd = cv_with('MSc Statistics'), ad_for("a bachelor's degree")
        why = engine.explain_match(cv, jd, score(cv, jd))['education']['bachelor']
        self.assertEqual((why['cv_wording'], why['how']), ('MSc', 'equivalent qualification'))

    def test_the_missing_degree_gets_advice(self):
        cv, jd = cv_with('BSc Mathematics'), ad_for('a PhD')
        advice = engine.analyze_requirements(cv, jd, score(cv, jd))
        self.assertEqual([item['keyword'] for item in advice], ['phd'])


class SkillsNextToOtherScripts(unittest.TestCase):
    JD = 'Data analyst. Requirements: Python, SQL and Tableau reports.'

    def test_skills_with_no_spaces_around_them_are_found(self):
        for cv in ('熟练使用Python和SQL，能用Tableau制作报表', 'PythonとSQLを使用。Tableauでレポート作成',
                   'Ｐｙｔｈｏｎ、ＳＱＬ、Ｔａｂｌｅａｕ', 'Python을 사용하고 SQL과 Tableau를'):
            with self.subTest(cv=cv):
                self.assertEqual(score(cv, self.JD)['overall_score'], 100)

    def test_short_and_punctuated_names(self):
        result = score('熟悉Go语言、R语言和C++开发，用.NET和Node.js', 'Requirements: Go, R, C++, .NET, Node.js')
        self.assertEqual(terms(result, 'missing_keywords'), set())

    def test_a_longer_word_still_does_not_count(self):
        self.assertNotIn('java', engine.extract_keywords_from_text('熟练使用JavaScript开发')['technical_skills'])

    def test_a_skill_the_cv_denies_does_not_count(self):
        for cv in ('没有Python经验，不会Java', '沒有AWS经验', '无Python、Java经验', 'Pythonの経験はありません', 'Java未経験', 'Python 경험 없음'):
            with self.subTest(cv=cv):
                self.assertEqual(engine.extract_keywords_from_text(cv)['technical_skills'], set())
        self.assertIn('kubernetes', engine.extract_keywords_from_text('没有停机地部署Kubernetes')['technical_skills'])

    def test_a_denial_ends_with_its_clause(self):
        for cv, held in (('不会Java，Python熟练', {'python'}), ('没有AWS，Python和SQL精通', {'python', 'sql'}), ('不会Java、Python', set()),
                         ('不会 Java，Python 熟练', {'python'}), ('没有Java，Python，SQL经验', set()), ('不熟悉Java, Python, SQL', set()),
                         ('Java，Python経験なし', set()), ('精通SQL，Python経験なし', {'sql'}),
                         ('精通Python 不要眼高手低，熟悉SQL', {'python', 'sql'}), ('需要精通Python不要转行的', {'python'})):
            with self.subTest(cv=cv):
                self.assertEqual(engine.extract_keywords_from_text(cv)['technical_skills'], held)

    def test_a_skill_the_ad_does_not_need(self):
        for jd in ('要求：熟悉Python和SQL，无需Java经验', '熟悉Python和SQL，不要求Java', '熟悉Python和SQL，不需要会Java', 'PythonとSQL。Java不要',
                   'Python、SQL。Java经验不是必须'):
            with self.subTest(jd=jd):
                self.assertEqual(engine.extract_keywords_from_text(jd, strict=True)['technical_skills'], {'python', 'sql'})

    def test_a_pasted_cv_is_accepted(self):
        from backend.resume_parser import extract_text_from_paste
        for cv in ('负责数据分析和报表制作，熟练使用Python和SQL。' * 4, 'データ分析とレポート作成を担当。PythonとSQLを使用。' * 3):
            with self.subTest(cv=cv):
                self.assertEqual(extract_text_from_paste(cv), (cv, None))
        for short in ('熟练使用Python和SQL', 'Python SQL Tableau'):
            self.assertIn('too short', extract_text_from_paste(short)[1])

    def test_and_is_not_read_as_or(self):
        for jd, choices in (('CIMA와 ACCA 필수', []), ('需要CIMA和ACCA', []), ('CIMA或ACCA', [frozenset({'cima', 'acca'})])):
            with self.subTest(jd=jd):
                self.assertEqual(engine.extract_keywords_from_text(jd, strict=True)['certification_alternatives'], choices)

    def test_the_job_ad_is_read_the_same_way(self):
        jd = '要求：熟悉Python和SQL，会用Tableau或Power BI。'
        result = score('Python, SQL', jd)
        self.assertEqual(terms(result, 'matched_keywords'), {'python', 'sql'})
        self.assertEqual(terms(result, 'missing_keywords'), {'tableau', 'power bi'})
        view = engine.locate_job_terms(jd, result)
        self.assertEqual(''.join(part['text'] for part in view), jd)
        self.assertEqual([part['text'] for part in view if 'keyword' in part], ['Python', 'SQL', 'Tableau', 'Power BI'])
        # The advice quotes the ad as it was written.
        self.assertIn('熟悉Python和SQL', engine.analyze_requirements('Python, SQL', jd, result)[0]['reason'])

    def test_a_full_stop_with_no_space_ends_the_sentence(self):
        jd = '要求Python。Jenkins is not required。必须会SQL。'
        self.assertEqual(engine.extract_keywords_from_text(jd, strict=True)['technical_skills'], {'python', 'sql'})
        advice = engine.analyze_requirements('Java', jd, score('Java', jd))
        self.assertEqual({item['reason'] for item in advice}, {'Job description: “要求Python”', 'Job description: “必须会SQL”'})

    def test_length_is_estimated_without_spaces(self):
        cv = '负责数据分析和报表制作。' * 100  # 1,100 characters, about 550 words
        self.assertEqual(engine.count_words(cv), 550)
        issues = {item['message'] for item in engine.analyze_ats_formatting(cv)['issues']}
        self.assertNotIn('Your CV seems very short', issues)
        length = next(item for item in engine.calculate_recruiter_tips_score(cv)['checklist'] if item['label'] == 'CV length')
        self.assertTrue(length['passed'])

    def test_a_short_chinese_cv_is_still_short(self):
        self.assertLess(engine.count_words('熟练使用Python和SQL'), 10)

    def test_other_text_counts_as_before(self):
        for text in ('', 'Built Python - APIs • SQL', 'José Ọlúṣọlá\nПривет мир', 'Python을 사용'):
            with self.subTest(text=text):
                self.assertEqual(engine.count_words(text), len(text.split()))


class SkillsSplitOverTwoLines(unittest.TestCase):
    def found(self, text):
        keywords = engine.extract_keywords_from_text(text)
        return set().union(*(keywords[category] for category in SKILLS))

    def test_a_wrapped_skill_counts(self):
        for text, term in (('Built machine\nlearning models', 'machine learning'),
                           ('Built machine \r\nlearning models', 'machine learning'),
                           ('Machine\nLearning', 'machine learning'),
                           ('Python, SQL, Machine\nLearning, Docker', 'machine learning'),
                           ('prepared monthly management\naccounts', 'management accounts'),
                           ('Wrote infrastructure\nas code', 'infrastructure as code'),
                           ('Ran services on Google\nCloud', 'gcp'),
                           ('Education\nBSc Computer\nScience, Example University', 'computer science'),
                           ('Machine\nLearning Models', 'machine learning'), ('SQL, Power\nBI Dashboards', 'power bi'),
                           ('Google\nCloud Platform', 'gcp'), ('Skills: SQL, Google\nCloud', 'gcp'), ('Skills: Microsoft\nOffice', 'microsoft office'),
                           ('BSc Computer\nScience University of Leeds', 'computer science'),
                           ('使用machine\nlearning技术', 'machine learning')):
            with self.subTest(text=text):
                self.assertIn(term, self.found(text))

    def test_neighbouring_list_items_do_not_make_a_skill(self):
        for text, term in (('Time Management\nAccounts Payable', 'management accounts'),
                           ('Team Management\nAccounts', 'management accounts'),
                           ('Operated the milling machine\nlearning new skills', 'machine learning'),
                           ('Machine\nLearning and Development Manager', 'machine learning'),
                           ('Azure, AWS\nCertified Scrum Master', 'aws certified'),
                           ('Cleaned sales data\nEntry to the role came later', 'data entry'),
                           ('Taught Key Stage\n1. Planned lessons', 'key stage 1'),
                           ('Built a machine\n\nlearning from others', 'machine learning'),
                           ('- machine\n- learning', 'machine learning'),
                           ('Google\nCloud Engineer\nJan 2020', 'gcp'), ('Microsoft\nOffice Manager', 'microsoft office'),
                           ('Software Engineer, Google\nCloud engineer, Example Ltd', 'gcp'), ('Data Analyst at Google\nCloud migrations', 'gcp'),
                           ('Project\nManagement Consultant', 'project management')):
            with self.subTest(text=text):
                self.assertNotIn(term, self.found(text))

    def test_no_more_breaks_are_closed_than_a_real_cv_has(self):
        self.assertEqual(len(engine._wrapped_breaks('Built machine\nlearning models\n' * 300)), engine._MOST_BREAKS)

    def test_a_denied_skill_stays_denied(self):
        self.assertNotIn('machine learning', self.found('No experience with machine\nlearning.'))

    def test_the_job_ad_is_read_the_same_way(self):
        jd = 'We need machine\r\nlearning, SQL, Python and deep \r\nlearning.'
        result = score('SQL. Machine learning.', jd)
        self.assertEqual(terms(result, 'missing_keywords'), {'python', 'deep learning'})
        view = engine.locate_job_terms(jd, result)
        self.assertEqual(''.join(part['text'] for part in view), jd)
        self.assertEqual([part['text'] for part in view if 'keyword' in part],
                         ['machine\r\nlearning', 'SQL', 'Python', 'deep \r\nlearning'])
        advice = {item['keyword'] for item in engine.analyze_requirements('SQL. Machine learning.', jd, result)}
        self.assertEqual(advice, {'python', 'deep learning'})


class AlwaysTrue(unittest.TestCase):
    PIECES = ('machine', 'learning', 'Management', 'Accounts', 'AWS', 'Certified', 'SQL', 'Go', 'R', 'PhD', "Master's",
              'degree', 'BSc', 'or', 'not required', '和', 'を使用', 'ＳＱＬ', '。', '，', '\n', '\r\n', ' \n ', '\n\n', ' ', ', ', '. ', 'İ', '🚀')

    def test_the_job_view_and_lists_hold_for_messy_text(self):
        rng = random.Random(207)
        for _ in range(250):
            cv, jd = (''.join(rng.choice(self.PIECES) + rng.choice((' ', '')) for _ in range(25)) for _ in range(2))
            with self.subTest(cv=cv, jd=jd):
                shown, reading, _ = engine._as_read(jd)
                self.assertEqual(len(shown), len(reading))
                result = score(cv, jd)
                view = engine.locate_job_terms(jd, result)
                self.assertEqual(''.join(part['text'] for part in view), jd)
                marked = {mark['keyword'] for part in view for mark in [part, *part.get('parts', [])] if 'keyword' in mark}
                self.assertEqual(marked, terms(result, 'matched_keywords') | terms(result, 'missing_keywords'))
                engine.explain_match(cv, jd, result)
                engine.analyze_requirements(cv, jd, result)
                for category in SKILLS:
                    self.assertLessEqual(result['category_scores'][category]['matched'],
                                         result['category_scores'][category]['total'])


if __name__ == '__main__':
    unittest.main()
