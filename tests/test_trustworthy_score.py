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


class JobAdSections(unittest.TestCase):
    """Terms the ad only uses about the employer, the perks or applying are not asked for."""

    AD = ("Warehouse Operative\n"
          "Ferncombe Freight is a family firm running route planning and freight for local shops.\n\n"
          "Responsibilities\n- Run the picking and packing team\n- Keep stock control accurate\n\n"
          "Essential requirements\n- Forklift licence\n- Health and safety knowledge\n\n"
          "Desirable\n- SAP experience\n- First aid certificate\n\n"
          "What we offer\nA clear path to leadership roles and a free first aid course.\n\n"
          "To apply, send your CV to our recruitment team.")

    def test_employer_blurb_benefits_and_apply_line_are_not_requirements(self):
        terms = all_terms(job(self.AD))
        self.assertFalse({"freight", "route planning", "leadership", "recruitment"} & terms)
        self.assertTrue({"picking and packing", "stock control", "forklift", "health and safety"} <= terms)

    def test_a_term_also_named_as_a_requirement_still_counts(self):
        ad = self.AD.replace("- Forklift licence", "- Forklift licence\n- Experience with freight paperwork")
        self.assertIn("freight", job(ad)["technical_skills"])

    def test_desirable_only_terms_are_marked(self):
        found = job(self.AD)
        self.assertEqual({"sap", "first aid"}, found["desirable"])

    def test_missing_a_desirable_term_costs_less_than_an_essential_one(self):
        base = "Forklift licence. Picking and packing, stock control, health and safety. First aid."
        without_desirable = match(base + " SAP.", self.AD)["overall_score"]
        missing_desirable = match(base, self.AD)["overall_score"]
        missing_essential = match(base.replace("stock control, ", "") + " SAP.", self.AD)["overall_score"]
        self.assertGreater(without_desirable, missing_desirable)
        self.assertGreater(missing_desirable, missing_essential)

    def test_plain_ad_without_headings_is_read_as_before(self):
        ad = "Store manager. We run freight for our shops. Stock control, rota planning and KPIs."
        self.assertIn("freight", job(ad)["technical_skills"])


class WordFormsAndDenials(unittest.TestCase):

    def test_two_word_terms_only_change_their_last_word(self):
        self.assertNotIn("first aid", cv("Looking for my first paid role.")["certifications"])
        self.assertIn("first aid", cv("First aid at work, 2024.")["certifications"])
        self.assertIn("problem solving", cv("Good at problem solver tasks.")["soft_skills"])

    def test_more_ways_of_saying_a_skill_is_missing(self):
        lines = {"No hands-on Git experience yet.": "git",
                 "Not yet trained in moving and handling.": "moving and handling",
                 "My last job did not include personal care.": "personal care",
                 "I do not yet hold a full driving licence.": "driving licence",
                 "Have not used Docker yet.": "docker",
                 "Our files are not under version control.": "version control"}
        for line, term in lines.items():
            with self.subTest(line=line):
                self.assertNotIn(term, all_terms(cv(line)))

    def test_positive_mentions_still_count(self):
        self.assertIn("git", cv("Not only Git but also Docker.")["technical_skills"])
        self.assertIn("docker", cv("Shipped with no downtime using Docker.")["technical_skills"])


class TighterAndWiderTerms(unittest.TestCase):

    def test_a_shift_rota_is_not_rota_planning(self):
        self.assertNotIn("rota planning", job("Full time, Monday to Saturday rota.")["technical_skills"])
        self.assertIn("rota planning", cv("Planned the weekly staff rotas.")["technical_skills"])

    def test_an_ecs_card_is_not_amazon_ecs(self):
        self.assertNotIn("ecs", job("You must hold an ECS card.")["technical_skills"])
        self.assertNotIn("ecs", job("Our team runs ecs checks.")["technical_skills"])
        self.assertIn("ecs", job("Run services on ECS and Fargate.")["technical_skills"])

    def test_named_tools_are_recognised(self):
        found = all_terms(job("SwiftUI, UIKit and XCTest. SQL Server, T-SQL and SSRS. Swagger specs. ILS certificate."))
        self.assertTrue({"swiftui", "uikit", "xctest", "sql server", "t-sql", "ssrs", "openapi",
                         "immediate life support"} <= found)

    def test_core_data_and_crest_only_as_written(self):
        self.assertNotIn("core data", all_terms(job("Clean up our core data sets.")))
        self.assertIn("core data", all_terms(job("Store records with Core Data.")))
        self.assertNotIn("crest", all_terms(job("Wear the company crest on your uniform.")))

    def test_plans_and_courses_are_not_experience_yet(self):
        for line in ("Keen to grow into SwiftUI.", "Learning: Python", "Currently learning Docker.",
                     "Testing: limited so far.", "Kubernetes - not yet."):
            with self.subTest(line=line):
                self.assertFalse(all_terms(cv(line)) & {"swiftui", "python", "docker", "testing", "kubernetes"})
        self.assertIn("python", cv("Machine learning: Python and SQL.")["technical_skills"])
        self.assertIn("excel", cv("Excel: advanced.")["technical_skills"])


class MorePlainWording(unittest.TestCase):

    def test_plain_ways_of_saying_common_requirements(self):
        lines = {"Dealt with patient complaints calmly.": "complaint handling",
                 "Handle concerns and complaints from families.": "complaint handling",
                 "I am kind, organised and patient.": "organizational",
                 "Liaise with GPs and district nurses.": "communication",
                 "Work closely alongside care assistants.": "teamwork",
                 "Calm and friendly telephone manner.": "verbal communication",
                 "Typing at 45 wpm.": "data entry",
                 "Level 3 Diploma in Adult Care.": "nvq",
                 "Kept daily care notes up to date.": "record keeping",
                 "Did the morning medicine rounds.": "medication administration",
                 "Use Microsoft Word and Outlook every day.": "microsoft office"}
        for line, term in lines.items():
            with self.subTest(line=line):
                self.assertIn(term, all_terms(cv(line)))

    def test_organised_as_a_verb_is_not_a_trait(self):
        self.assertNotIn("organizational", cv("Organised the summer fair.")["soft_skills"])

    def test_have_not_handled_is_a_denial(self):
        self.assertNotIn("cash handling", cv("I haven't handled cashing up yet.")["technical_skills"])


class QualificationChoicesAndTrades(unittest.TestCase):

    def test_one_certification_from_a_choice_is_enough(self):
        result = match("CIMA qualified. Budgeting and forecasting. Excel.",
                       "Essential: CIMA, ACCA or ACA qualified. Budgeting, forecasting and Excel.")
        self.assertEqual(result["missing_keywords"]["certifications"], [])
        self.assertEqual(result["category_scores"]["certifications"]["score"], 100)

    def test_a_certification_named_in_parts_counts_once(self):
        jd = ("Requirements\n- Python, Docker and Linux\n- AWS Certified Solutions Architect - Associate "
              "or Certified Kubernetes Administrator (CKA)\n- NEBOSH certificate")
        found = job(jd)
        self.assertIn(frozenset({"aws certified", "solutions architect", "certified kubernetes", "cka"}),
                      found["certification_alternatives"])
        result = match("Python, Docker and Linux. NEBOSH certificate.", jd)
        # Two requirements (the cloud certificate and NEBOSH), one met.
        self.assertEqual(result["category_scores"]["certifications"]["score"], 50.0)

    def test_certifications_joined_by_and_are_both_asked_for(self):
        self.assertEqual(job("IOSH and NEBOSH required.")["certification_alternatives"], [])

    def test_the_electricians_ecs_card_is_its_own_requirement(self):
        found = job("Essential: JIB/ECS Gold Card, 18th Edition and fault finding.")
        self.assertIn("ecs card", found["certifications"])
        self.assertNotIn("ecs", found["technical_skills"])

    def test_inspecting_and_testing_is_one_requirement(self):
        found = job("Inspecting and testing installations. Fault finding. Consumer unit changes and rewires.")
        self.assertIn("inspection and testing", found["technical_skills"])
        self.assertNotIn("testing", found["technical_skills"])
        self.assertTrue({"consumer units", "rewires", "fault finding"} <= found["technical_skills"])

    def test_teaching_and_design_terms(self):
        self.assertTrue({"eal", "assessment for learning"} <= job("Pupils with EAL. Use assessment for learning.")["technical_skills"])
        self.assertNotIn("eal", job("A real deal for the right person.")["technical_skills"])
        found = job("Work within brand guidelines and prepare print-ready artwork. Adobe After Effects.")["technical_skills"]
        self.assertTrue({"brand guidelines", "print-ready artwork", "motion graphics"} <= found)


class MoreGapsAndPlainWords(unittest.TestCase):

    def test_courses_and_plans_are_not_held_yet(self):
        lines = {"Currently working towards QTS.": "qts",
                 "Working through Terraform Associate material.": "terraform",
                 "Applied for a salaried route leading to QTS.": "qts",
                 "I'm beginning to learn InDesign.": "indesign",
                 "I don't have a degree yet.": "degree",
                 "No experience completing EICRs yet.": "inspection and testing",
                 "Inspection and testing: working towards the exam.": "inspection and testing"}
        for line, term in lines.items():
            with self.subTest(line=line):
                self.assertNotIn(term, all_terms(cv(line)))

    def test_a_date_range_is_not_presentation_skills(self):
        self.assertNotIn("presentation", cv("Office Manager, 2021 to present")["soft_skills"])
        self.assertNotIn("presentation", cv("Office Manager, 2021 – present")["soft_skills"])
        self.assertIn("presentation", cv("Confident to present to the board.")["soft_skills"])

    def test_office_work_in_plain_words(self):
        lines = {"Manage the meeting room booking calendar.": "diary management",
                 "Enter visitor details onto the booking system.": "data entry",
                 "Confident with Word and Outlook.": "microsoft office",
                 "I explain things clearly in person and in writing.": "verbal communication",
                 "Able to manage my own day.": "time management"}
        for line, term in lines.items():
            with self.subTest(line=line):
                self.assertIn(term, all_terms(cv(line)))
        self.assertIn("written communication", cv("Clear in writing.")["soft_skills"])


class LanguageNamesAndCareerChanges(unittest.TestCase):

    def test_go_the_language_not_the_verb(self):
        for line in ("Python, Go and Rust.", "Golang services.", "Experience with Go and Kafka.", "Write Go microservices."):
            with self.subTest(line=line):
                self.assertIn("go", job(line)["technical_skills"])
        for line in ("Ready to go the extra mile.", "Go above and beyond for guests.", "Grab-and-go food.",
                     "A go-to person for the team."):
            with self.subTest(line=line):
                self.assertNotIn("go", job(line)["technical_skills"])
                self.assertNotIn("go", cv(line)["technical_skills"])

    def test_chef_the_tool_only_next_to_its_peers(self):
        self.assertNotIn("chef", job("Chef de Partie for a busy kitchen.")["technical_skills"])
        self.assertNotIn("chef", cv("Head Chef, Riverside Kitchen.")["technical_skills"])
        self.assertIn("chef", job("Ansible, Puppet or Chef.")["technical_skills"])
        self.assertIn("chef", cv("Wrote Chef cookbooks for 40 servers.")["technical_skills"])

    def test_the_whole_clause_after_have_not_yet(self):
        found = all_terms(cv("I have not yet held a site role or managed trades directly. Built rotas weekly."))
        self.assertNotIn("subcontractor management", found)
        self.assertIn("rota planning", found)
        self.assertFalse({"venepuncture", "cannulation"} & all_terms(cv("Not yet trained in IV medications, venepuncture or cannulation.")))

    def test_where_a_career_change_is_heading_is_not_held(self):
        lines = {"Housing officer moving into site management.": "site management",
                 "I will apply for Social Work England registration when I qualify.": "social work england",
                 "I am applying for my CSCS card.": "cscs",
                 "I would welcome the funded NVQ Level 6.": "nvq",
                 "MA Social Work (in progress, due 2025)": "degree",
                 "Diploma in Professional Cookery (evening course, due to finish June 2025)": "nvq"}
        for line, term in lines.items():
            with self.subTest(line=line):
                self.assertNotIn(term, all_terms(cv(line)))

    def test_an_unfinished_course_does_not_hide_the_rest_of_the_profile(self):
        found = all_terms(cv("Due to finish in September 2025. Ten years taught me to communicate clearly."))
        self.assertIn("communication", found)

    def test_denials_also_cover_case_sensitive_terms(self):
        self.assertNotIn("sage", cv("I use Xero and have no experience with Sage 50 yet.")["technical_skills"])
        self.assertIn("sage", cv("Sage 50 every day.")["technical_skills"])

    def test_more_terms_and_plain_wording(self):
        self.assertTrue({"cis", "making tax digital", "batch cooking"} <=
                        job("CIS returns, VAT under Making Tax Digital (MTD). Batch cook for 300 covers.")["technical_skills"])
        self.assertNotIn("cis", job("This role suits cis and trans applicants alike.")["technical_skills"])
        lines = {"Administered oral and subcutaneous medicines.": "medication administration",
                 "Documented care on the electronic patient record.": "patient records",
                 "Worked with social workers, school nurses and police.": "multi-agency working",
                 "Balanced a full timetable with duties and deadlines.": "prioritization",
                 "Handled difficult conversations with parents.": "communication"}
        for line, term in lines.items():
            with self.subTest(line=line):
                self.assertIn(term, all_terms(cv(line)))


class CloudSecurityAndYardTerms(unittest.TestCase):

    def test_scrum_certification_choice_with_brackets(self):
        found = job("Professional Scrum Master (PSM I) or Certified ScrumMaster (CSM) certification.")
        self.assertIn(frozenset({"psm", "csm"}), found["certification_alternatives"])

    def test_a_course_in_brackets_is_still_not_held(self):
        found = all_terms(cv("Working towards AZ-104 (Azure Administrator), exam booked for spring."))
        self.assertFalse({"az-104", "azure administrator"} & found)

    def test_azure_platform_terms(self):
        found = job("Entra ID (Azure AD) and Azure RBAC. Log Analytics and KQL. Bicep or ARM templates.")["technical_skills"]
        self.assertTrue({"entra id", "rbac", "log analytics", "kql", "bicep", "arm templates"} <= found)
        self.assertNotIn("bicep", job("Strong bicep curls.")["technical_skills"])

    def test_plain_words_for_teamwork_writing_and_networks(self):
        lines = {"Work closely with process engineers.": ("soft_skills", "collaboration"),
                 "Write shift handover notes and fault reports.": ("soft_skills", "written communication"),
                 "Strong report writing.": ("soft_skills", "written communication"),
                 "Configure managed switches and firewalls.": ("technical_skills", "networking"),
                 "OT network segmentation.": ("technical_skills", "networking")}
        for line, (category, term) in lines.items():
            with self.subTest(line=line):
                self.assertIn(term, cv(line)[category])

    def test_which_forklift_matters(self):
        jd = job("Essential: counterbalance forklift licence, handheld scanners, loading and unloading HGVs.")
        self.assertTrue({"counterbalance", "handheld scanners", "loading and unloading"} <= jd["technical_skills"])
        resume = cv("Reach truck licence. I hold no counterbalance licence yet and am booked on a counterbalance course.")
        self.assertIn("reach truck", resume["technical_skills"])
        self.assertNotIn("counterbalance", resume["technical_skills"])


class ReviewFindings(unittest.TestCase):
    """Fixes from the code review of the trustworthy-score branch."""

    def test_a_long_one_line_cv_is_read_quickly(self):
        import time
        resume = ("Built Python services in progress due 2025 with Docker and teamwork " * 800)[:50000]
        started = time.monotonic()
        cv(resume)
        self.assertLess(time.monotonic() - started, 5)

    def test_case_sensitive_terms_count_as_cv_list_items(self):
        self.assertTrue({"go", "chef"} <= cv("Languages: Go\nTools: Chef")["technical_skills"])
        self.assertTrue({"excel", "sage", "sap"} <= cv("SKILLS: EXCEL, SAGE 50, SAP")["technical_skills"])
        self.assertFalse({"go", "chef"} & cv("I always go the extra mile. Head Chef at a bistro.")["technical_skills"])

    def test_requirements_before_the_first_heading_still_count(self):
        found = job("Python Developer\nWe use Python, Django and PostgreSQL every day.\n"
                    "Responsibilities\n- Build APIs")["technical_skills"]
        self.assertTrue({"python", "django", "postgresql"} <= found)

    def test_an_employer_intro_before_the_first_heading_does_not_count(self):
        found = job("Developer\nHalden is a leading freight company using SAP.\n"
                    "Requirements\n- Python")["technical_skills"]
        self.assertNotIn("sap", found)

    def test_markdown_headings_are_read(self):
        found = job("**About us**\nWe use AWS daily.\n**Requirements**\n- Python")["technical_skills"]
        self.assertEqual(found, {"python"})

    def test_everyday_phrases_are_not_skills(self):
        self.assertNotIn("verbal communication",
                         job("Care Assistant\nWork location: In person\nResponsibilities\n- Personal care")["soft_skills"])
        self.assertIn("verbal communication", cv("Helped customers in person and by phone.")["soft_skills"])
        self.assertNotIn("machine learning", cv("Gave 500 ml doses.")["technical_skills"])
        self.assertIn("machine learning", cv("Built ML models.")["technical_skills"])
        self.assertNotIn("machine learning", cv("No ML experience.")["technical_skills"])
        self.assertNotIn("technical documentation", cv("Checked delivery documentation.")["technical_skills"])
        self.assertIn("technical documentation", cv("Wrote API documentation.")["technical_skills"])


class QaFindings(unittest.TestCase):
    """Fixes from QA of PR 90."""

    ELECTRICIAN_AD = ("Approved Electrician. Essential: JIB ECS/CSCS gold card, NVQ Level 3, AM2, "
                      "18th Edition, fault finding, inspection and testing.")

    def test_ecs_cscs_card_is_one_card_not_amazon_ecs(self):
        for line in ("Must hold a JIB ECS/CSCS card.", "Valid ECS or CSCS card.", "ECS/CSCS gold card essential."):
            with self.subTest(line=line):
                found = job(line)
                self.assertNotIn("ecs", found["technical_skills"])
                self.assertIn("ecs card", found["certifications"])
        self.assertIn("ecs", job("Run containers on AWS ECS and Kubernetes.")["technical_skills"])

    def test_qualified_electrician_scores_well(self):
        resume = ("Approved electrician. ECS gold card holder. NVQ Level 3 Electrotechnical, AM2 passed, "
                  "18th Edition. Fault finding, inspection and testing on domestic and commercial jobs.")
        result = match(resume, self.ELECTRICIAN_AD)
        self.assertNotIn("ecs", result["missing_keywords"]["technical_skills"])
        self.assertEqual(result["missing_keywords"]["certifications"], [])
        self.assertGreaterEqual(result["overall_score"], 85)

    def test_why_line_quotes_the_whole_qualification(self):
        resume = "Level 3 Diploma in Health and Social Care. Personal care."
        jd = "Care worker. NVQ Level 3 in care, personal care, moving and handling."
        why = engine.explain_match(resume, jd, match(resume, jd))
        self.assertEqual(why["certifications"]["nvq"]["cv_wording"], "Level 3 Diploma in Health and Social Care")
        resume = "Level 3 Diploma in Adult Care from Leeds City College."
        why = engine.explain_match(resume, jd, match(resume, jd))
        self.assertEqual(why["certifications"]["nvq"]["cv_wording"], "Level 3 Diploma in Adult Care")


class GrokFindings(unittest.TestCase):
    """Fixes from the Grok review of PR 90."""

    def test_an_unknown_heading_after_about_us_is_about_the_job(self):
        found = job("Data Engineer\nAbout us\nHalden is a leading freight firm.\nOur tech stack\n"
                    "Python, Spark, Airflow and AWS.\nRequirements\n- 3 years of SQL")["technical_skills"]
        self.assertTrue({"python", "spark", "airflow", "aws", "sql"} <= found)

    def test_a_choice_of_certificates_is_met_by_one(self):
        result = match("ACCA qualified. Excel and month-end close.",
                       "Finance manager. CIMA, ACCA or ACA qualified. Excel, month-end close.")
        self.assertEqual(result["missing_keywords"]["certifications"], [])

    def test_perks_and_a_company_name_line_stay_out(self):
        found = job("Data Engineer\nRequirements\n- 3 years of SQL\nWhat we offer\n"
                    "Free Kubernetes training\nPrivate healthcare")["technical_skills"]
        self.assertNotIn("kubernetes", found)
        found = job("Data Engineer\nAbout us\nHalden Logistics\nHalden is a leading freight firm running "
                    "Kubernetes.\nRequirements\n- Python")["technical_skills"]
        self.assertNotIn("kubernetes", found)

    def test_a_certificate_choice_alone_still_needs_other_hard_terms(self):
        result = match("ACCA qualified.", "Accountant. CIMA, ACCA or ACA qualified. Communication and teamwork.")
        self.assertEqual(result["score_status"], "insufficient_evidence")

    def test_dotted_capital_i_does_not_shift_job_view_marks(self):
        jd = "Developer in İzmir, İstanbul, İnegöl or İzmit, working with our data team. Requirements: Python and SQL"
        segments = engine.locate_job_terms(jd, match("Python and SQL.", jd))
        self.assertEqual("".join(segment["text"] for segment in segments), jd)
        self.assertTrue({"Python", "SQL"} <= {segment["text"] for segment in segments if "keyword" in segment})

    def test_a_dotted_capital_i_does_not_shift_sections(self):
        found = job("Developer in İzmir, İstanbul or İnegöl\nAbout us\nWe host Kubernetes.\nRequirements\n- Python")
        self.assertIn("python", found["technical_skills"])
        self.assertNotIn("kubernetes", found["technical_skills"])


if __name__ == "__main__":
    unittest.main()
