"""Skills the score used to miss (#208), and CV length without spaces (#205).

English skills written against Chinese or Japanese text were missed, and so
was a skill split over two lines.
Every CV and job ad here is made up.
"""
import random
import textwrap
import unittest
from unittest import mock

from backend import keyword_engine as engine

SKILLS = ('technical_skills', 'soft_skills', 'certifications', 'education')


def score(cv, jd):
    return engine.calculate_match(engine.extract_keywords_from_text(cv),
                                  engine.extract_keywords_from_text(jd, strict=True))


def terms(result, key):
    return {term for category in SKILLS for term in result[key].get(category, [])}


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

    # "No Python experience" on a CV and "Python not needed" in an ad are not
    # read in these languages, so Python counts: Shola's choices, 29 Dec 2026
    # and 1 Jan 2027. Reading them took skills from people whose line was about
    # a team or the past, and from ads that welcome any level of experience.
    def test_a_cv_that_says_no_keeps_the_skill(self):
        for cv, held in (('没有Python经验，不会Java', {'python', 'java'}), ('沒有AWS经验', {'aws'}), ('无Python、Java经验', {'python', 'java'}),
                         ('Pythonの経験はありません', {'python'}), ('Java未経験', {'java'}), ('Python 경험 없음', {'python'}),
                         ('没有停机地部署Kubernetes', {'kubernetes'})):
            with self.subTest(cv=cv):
                self.assertEqual(engine.extract_keywords_from_text(cv)['technical_skills'], held)

    def test_every_skill_in_a_cv_list_counts(self):
        for cv, held in (('不会Java，Python熟练', {'java', 'python'}), ('没有AWS，Python和SQL精通', {'aws', 'python', 'sql'}), ('不会Java、Python', {'java', 'python'}),
                         ('不会 Java，Python 熟练', {'java', 'python'}), ('没有Java，Python，SQL经验', {'java', 'python', 'sql'}),
                         ('不熟悉Java, Python, SQL', {'java', 'python', 'sql'}), ('Java，Python経験なし', {'java', 'python'}), ('精通SQL，Python経験なし', {'sql', 'python'}),
                         ('精通Python 不要眼高手低，熟悉SQL', {'python', 'sql'}), ('需要精通Python不要转行的', {'python'})):
            with self.subTest(cv=cv):
                self.assertEqual(engine.extract_keywords_from_text(cv)['technical_skills'], held)

    def test_no_near_a_skill_keeps_it(self):
        for cv, held in (('负责运维，没有 AWS 中断', {'aws'}), ('优化代码，无 SQL 注入漏洞', {'sql'}), ('没有 Python 以外的语言经验', {'python'}),
                         ('犯罪记录：无\n\nPython 开发 3 年', {'python'}), ('离职原因：无\nPython, SQL', {'python', 'sql'}),
                         ('没有Java but strong Python', {'java', 'python'}), ('Skills: Java Python SQL 未経験 AWS', {'java', 'python', 'sql', 'aws'}),
                         ('SQL不会出错', {'sql'}), ('Skills: SQL, Python経験なし', {'sql', 'python'})):
            with self.subTest(cv=cv):
                self.assertEqual(engine.extract_keywords_from_text(cv)['technical_skills'], held)

    def test_more_cv_ways_to_say_no_keep_the_skill(self):
        for cv, held in (('Pythonを使ったことがない', {'python'}), ('Java不会', {'java'}), ('Java：なし', {'java'}), ('Java：无', {'java'}), ('没有实际Java经验', {'java'}),
                         ('Python을 사용한 경험이 없습니다', {'python'}), ('没有Java以及Python经验', {'java', 'python'}), ('不会用Python写代码', {'python'}),
                         ('没有Python开发经验', {'python'}), ('没有machine learning经验', {'machine learning'}), ('Machine Learning未経験', {'machine learning'})):
            with self.subTest(cv=cv):
                self.assertEqual(engine.extract_keywords_from_text(cv)['technical_skills'], held)

    # Each group below is every start with every ending, with and without
    # spaces around the skill, so one wording can't pass by luck.
    @staticmethod
    def lines(starts, endings):
        for start in starts:
            for ending in endings:
                yield start.format('Python') + ending
                yield start.format(' Python ').strip() + ending

    def assert_python_counts(self, lines, **kwargs):
        for line in lines:
            with self.subTest(line=line):
                found = engine.extract_keywords_from_text(f'{line}\nSQL', **kwargs)['technical_skills']
                self.assertEqual(found, {'python', 'sql'})

    def test_an_ad_that_turns_people_away_keeps_the_skill(self):
        chinese = ('没有{}经验', '无{}经验', '缺乏{}经验', '不会{}', '不能没有{}经验')
        self.assert_python_counts(self.lines(chinese, ('的不要', '，请勿投递', '者不录用', '者免谈', '不要投', '也不行', '的话无法胜任', '的也可能被拒', '')), strict=True)
        self.assert_python_counts(self.lines(('不接受无{}经验', '拒绝没有{}经验', '谢绝不会{}'), ('的人', '者')), strict=True)
        japanese = ('{}経験がない', '{}未経験の', '{}の経験がない')
        self.assert_python_counts(self.lines(japanese, ('方は不可', '方は応募できません', '方はご遠慮ください')), strict=True)
        self.assert_python_counts(self.lines(('{} 경험이 없는', '{} 경험 없는'), (' 분은 지원할 수 없습니다', ' 지원자 불가')), strict=True)
        self.assert_python_counts(('Python 경험 없으면 지원 불가', 'Python未経験者は歓迎しません', '必須: Python\n経験ない方も歓迎'), strict=True)

    def test_an_ad_that_says_a_skill_is_not_needed_keeps_it(self):
        self.assert_python_counts(self.lines(('无需{}经验', '不要求{}', '不需要{}经验', '不必会{}'), ('', '。', '，会英语即可')), strict=True)
        self.assert_python_counts(self.lines(('没有{}经验', '无{}经验', '不会{}'), ('也可', '亦可', '也没关系', '也可以申请')), strict=True)
        self.assert_python_counts(self.lines(('{}経験', '{}の経験'), ('不問', 'がなくても可', 'なしでも可')), strict=True)
        self.assert_python_counts(('Python未経験可', 'Python未経験者歓迎', 'Python 경험이 없어도 가능', 'Python 경험 무관'), strict=True)

    def test_a_cv_line_about_others_or_the_past_keeps_the_skill(self):
        self.assert_python_counts(self.lines(('为没有{}经验', '给无{}经验', '帮助没有{}经验', '培训不会{}'), ('的同事提供支持', '的新人')))
        self.assert_python_counts(self.lines(('没有{}经验', '无{}经验', '不会{}'), ('的同事由我指导', '的新人培训')))
        self.assert_python_counts(self.lines(('从无{}经验', '从没有{}经验'), ('到精通', '到独立开发')))
        self.assert_python_counts(self.lines(('{}経験がない', '{}未経験の'), ('新人を指導', 'メンバーを育成', '社員向けに研修')))
        self.assert_python_counts(self.lines(('{} 경험이 없는',), (' 팀원을 교육', ' 고객 지원')))
        self.assert_python_counts(('最初没有Python经验，现在精通', '并非没有Python经验', 'Python経験なしから始めた', 'Python 경험 없이 시작',
                            '编写无需Python知识的工具', '团队没有 Python 经验，我主导引入', '转行前没有 Python 经验，现已三年开发经验',
                            'Python 経験がない方でも使えるツールを開発', 'Python 資格なし、実務3年'))

    def test_a_cv_that_says_no_keeps_the_skill_however_it_is_written(self):
        self.assert_python_counts(self.lines(('没有{}经验', '无{}经验', '从未使用过{}', '没接触过{}', '不会{}', '不擅长{}'), ('', '。', '，参加过培训')))
        self.assert_python_counts(self.lines(('没有{}经验',), ('的应届毕业生',)))
        self.assert_python_counts(self.lines(('{}',), ('经验：无', '没有经验', '没用过', '不会', '：无')))
        self.assert_python_counts(self.lines(('{}',), ('実務未経験', 'は使えません', 'の知識はありません', 'の実務経験なし', '：なし')))
        self.assert_python_counts(self.lines(('{}',), ('미경험', '실무 경험 없음', ': 없음', '경험이 없습니다', '못함')))

    def test_every_skill_near_a_no_counts(self):
        for cv, held in (('Python，SQL Server，Java不会', {'python', 'sql', 'sql server', 'java'}), ('Python，Java没用过', {'python', 'java'}), ('Python, Java 경험 없음', {'python', 'java'}),
                         ('从没用过Python', {'python'}), ('不会Java，Python开发', {'java', 'python'}), ('无Python经验但参加过培训', {'python'}),
                         ('Python経験なし（研修受講中）', {'python'}), ('Python 경험 없음 교육 수강 예정', {'python'}), ('Java経験なし、サポート業務', {'java'}),
                         ('其他技能：没有 Java', {'java'}), ('编程语言：无 Python', {'python'})):
            with self.subTest(cv=cv):
                self.assertEqual(engine.extract_keywords_from_text(cv)['technical_skills'], held)
        for jd, held in (('没有学历要求 Java经验不要', {'java'}), ('无年龄限制 Java经验不是必须', {'java'}), ('没有Java，Python经验不要', {'java', 'python'}),
                         ('Python経験必須ではありますが、研修もあります', {'python'}), ('Python経験は必須ではありません', {'python'}), ('不要求Java，Python开发', {'java', 'python'}),
                         ('无Python经验可', {'python'}), ('没有Python经验可以申请', {'python'}), ('没有Python经验也没有关系', {'python'}), ('Python経験なし可', {'python'}),
                         ('Python経験がない方も歓迎', {'python'}), ('Python 경험이 없으셔도 됩니다', {'python'}), ('Python 경험이 없는 분도 지원 가능', {'python'})):
            with self.subTest(jd=jd):
                self.assertEqual(engine.extract_keywords_from_text(jd, strict=True)['technical_skills'], held)

    def test_more_lines_about_others_or_the_past(self):
        self.assert_python_counts(self.lines(('入社時は{}未経験', '当初は{}経験なし'), ('、現在はリード',)))
        self.assert_python_counts(self.lines(('{}未経験者', '{}経験がないメンバー'), ('を採用し戦力化', 'に導入')))
        self.assert_python_counts(self.lines(('说服没有{}经验', '使不懂{}', '管理无{}经验', '没有{}经验'), ('的管理层上云', '的同事能够自助取数', '的团队')))
        self.assert_python_counts(('Python未経験のチームに導入', 'Python 경험이 없는 팀을 관리'))

    def test_more_ads_that_say_a_skill_is_not_needed_keep_it(self):
        self.assert_python_counts(self.lines(('没有{}经验', '无{}经验', '不懂{}'), ('没关系', '没有关系', '不要紧', '无妨')), strict=True)
        self.assert_python_counts(self.lines(('{}经验',), ('不限', '没有要求', '无要求')), strict=True)
        self.assert_python_counts(('对Python没有要求', '对Python不做要求', '没有Python要求', 'Python零基础也可'), strict=True)
        self.assert_python_counts(self.lines(('{}経験', '{}の経験'), ('は問いません', 'は必要ありません', 'は必要ない', 'を問わず')), strict=True)
        self.assert_python_counts(('Python未経験の方も歓迎します', 'Python未経験者歓迎いたします'), strict=True)
        self.assert_python_counts(self.lines(('{} 경험', '{} 경험은', '{}은'), (' 필요 없음', ' 필요 없습니다', ' 필수가 아닙니다')), strict=True)
        self.assert_python_counts(('Python 미경험자 지원 가능', 'Python 미경험자도 환영', 'Python 경험이 없는 분 지원 가능'), strict=True)
        self.assert_python_counts(('不会Python可不行', '没有Python经验可不行', 'Python经验不限于开发', 'Python未経験の方は歓迎しておりません',
                            'Python 미경험자 지원 불가', 'Python 경험이 필요합니다', 'Python経験が必要です'), strict=True)

    def test_more_cvs_that_say_no_keep_the_skill(self):
        self.assert_python_counts(self.lines(('{}', '对{}'), ('不了解', '不太了解', '一无所知', '零基础')))
        self.assert_python_counts(self.lines(('{}の経験は', '{}の知識は'), ('全くありません', 'まだありません', '全くない')))
        self.assert_python_counts(('Python未経験のため研修中', 'Python未経験なので研修中', 'Python 경험 전혀 없음', 'Python 경험이 아직 없습니다',
                            'Python 할 줄 모름', 'Python 다룰 줄 모릅니다'))

    def test_words_that_only_look_like_a_waiver_or_a_change(self):
        self.assert_python_counts(('熟悉Python 不限学历', '没有Python经验者可绕道', '学历：无 Python要求：3年以上', 'Python 미경험자 환영하지 않습니다', 'Python 경험이 없는 분 지원 가능하지 않습니다',
                            'Python、SQL問わず実務経験必須', 'Python 또는 SQL 상관없이 능숙', 'Python 필수 아니면 SQL 필수', 'Python経験が必要ないわけではありません'), strict=True)
        self.assert_python_counts(('编写Python零基础教程', 'Python零基础起步，现已精通', 'Python 할 줄 몰랐지만 지금은 능숙'))
        self.assert_python_counts(('Python未経験者として入社', 'Python未経験の新人として入社', '我是没有Python经验的新人', '即使没有Python经验的情况下也能快速学习',
                            'SQLをはじめPython未経験', '入社時からPython経験なし', '元々営業でPython未経験'))

    def test_a_skill_the_ad_does_not_need_still_counts(self):
        for jd in ('要求：熟悉Python和SQL，无需Java经验', '熟悉Python和SQL，不要求Java', '熟悉Python和SQL，不需要会Java', 'PythonとSQL。Java不要',
                   'Python、SQL。Java经验不是必须'):
            with self.subTest(jd=jd):
                self.assertEqual(engine.extract_keywords_from_text(jd, strict=True)['technical_skills'], {'python', 'sql', 'java'})

    def test_any_level_of_experience_is_about_the_level(self):
        for jd, held in (('기술스택: Java, Python, SQL 경력무관', {'java', 'python', 'sql'}), ('기술스택: Java, Python, SQL (경력무관)', {'java', 'python', 'sql'}),
                         ('Java 경력무관 신입가능', {'java'}), ('Java 백엔드 개발자 채용 경력무관 학력무관', {'java'}), ('Java 경력 필요 없음', {'java'}),
                         ('技能：Java、Python 经验不限', {'java', 'python'}), ('Java 经验不限 学历不限', {'java'}), ('招聘 Java 工程师，经验不限', {'java'}),
                         ('Java 経験不問', {'java'}), ('開発言語：Java、Python 経験不問', {'java', 'python'}), ('Javaエンジニア 経験不問', {'java'}),
                         ('無需 OT, SQL, Python 經驗', {'sql', 'python'}), ('無需加班，SQL, Python 經驗', {'sql', 'python'}), ('AWS 不要リソースの削除とコスト管理', {'aws'})):
            with self.subTest(jd=jd):
                self.assertEqual(engine.extract_keywords_from_text(jd, strict=True)['technical_skills'], held)

    def test_or_equivalent_makes_a_choice(self):
        for jd in ('要求：CIMA、ACCA或同等资格，熟悉Excel和SQL', '必須：CIMA、ACCAまたは同等の資格、ExcelとSQL', 'CIMA, ACCA 또는 동등한 자격, Excel, SQL'):
            with self.subTest(jd=jd):
                self.assertEqual(score('CIMA, Excel, SQL', jd)['overall_score'], 100)

    def test_a_word_for_and_never_makes_a_choice(self):
        skills = '. Excel, SQL and Python.'
        for names in ('PMP 和 CISSP 或 CISM', 'PMP和CISSP或CISM', 'PMP 与 CISSP 或者 CISM', 'PMP 및 CISSP 또는 CISM',
                      'PMPとCISSPまたはCISM', 'PMP以及CISSP或CISM', 'CISSP或CISM和PMP'):
            with self.subTest(names=names):
                result = score('PMP, Excel, SQL, Python', names + skills)
                self.assertEqual(terms(result, 'missing_keywords'), {'cissp', 'cism'})
        for names in ('CIMA，或ACCA', 'CIMA、或者 ACCA', 'CIMA或ACCA'):
            with self.subTest(names=names):
                self.assertEqual(score('CIMA, Excel, SQL, Python', names + skills)['overall_score'], 100)
        # The advice and the fields of study follow the same rule.
        jd = '熟悉Java和Python或Scala'
        advice = {item['keyword'] for item in engine.analyze_requirements('Java', jd, score('Java', jd))}
        self.assertEqual(advice, {'python', 'scala'})
        fields = engine.extract_keywords_from_text('Bachelor degree: physics和chemistry或mathematics', strict=True)
        self.assertNotIn('physics', set().union(*fields['education_alternatives']))

    def test_or_equivalent_list_may_follow_another_clause(self):
        for jd in ('熟悉Excel，持有CIMA、ACCA或同等资格', '持有ＣＩＭＡ、ＡＣＣＡ或同等资格', '本公司，' * 60 + 'CIMA、ACCA或同等资格',
                   '要求PMP，并持有CIMA、ACCA或同等资格'):
            with self.subTest(jd=jd[-40:]):
                self.assertEqual(engine.extract_keywords_from_text(jd, strict=True)['certification_alternatives'],
                                 [{'cima', 'acca'}])

    def test_a_word_between_names_ends_the_choice(self):
        # As "and" does in English. Someone with only the PMP is told what is missing.
        skills = '. Excel, SQL.'
        for names in ('PMP和CISSP或同等资格', 'PMP和CISSP或相关经验', 'PMPとCISSPまたは同等の資格',
                      'PMP 및 CISSP 또는 동등 자격 필수', '持有 PMP 且 CISSP 或同等资格', 'PMP 并 CISSP 或同等资格',
                      'PMP和CISSP、CIMA或同等资格', '持有PMP和CISSP，CIMA或同等资格', 'PMP and CISSP、CIMA 或同等资格',
                      'PMP 两者 CISSP 或同等资格'):
            with self.subTest(names=names):
                choices = engine.extract_keywords_from_text(names + skills, strict=True)['certification_alternatives']
                self.assertNotIn('pmp', set().union(*choices))
                missing = terms(score('PMP, Excel, SQL', names + skills), 'missing_keywords')
                self.assertEqual(missing, {'cissp', 'cima'} if 'CIMA' in names else {'cissp'})

    def test_a_choice_beside_another_certificate_is_kept(self):
        for names in ('PMP优先\nCISSP或CISM', 'CISSP或CISM证书，PMP优先', 'CISSP 또는 CISM 자격증 PMP 우대', 'CISSP或CISM和PMP'):
            with self.subTest(names=names):
                self.assertEqual(engine.extract_keywords_from_text(names, strict=True)['certification_alternatives'],
                                 [{'cissp', 'cism'}])
        # One certificate read in two parts is still one.
        jd = 'PMP和Certified Kubernetes Administrator (CKA)'
        self.assertEqual(engine.extract_keywords_from_text(jd, strict=True)['certification_alternatives'],
                         [{'certified kubernetes', 'cka'}])

    def test_full_width_headings_set_the_priority(self):
        for heads in (('Desirable：', 'Essential：'), ('Desirable:', 'Essential:')):
            jd = '{}\nDocker\n{}\nPython, SQL and Excel'.format(*heads)
            found = {item['keyword']: item['priority'] for item in engine.analyze_requirements('Java', jd, score('Java', jd))}
            self.assertEqual(found, {'docker': 'preferred', 'python': 'required', 'sql': 'required', 'excel': 'required'})
        for colon in ':：':
            jd = f'Requirements{colon}\nPython\nHelpful but not essential{colon}\nDocker'
            found = {item['keyword']: item['priority'] for item in engine.analyze_requirements('Java', jd, score('Java', jd))}
            self.assertEqual(found, {'python': 'required', 'docker': 'preferred'})

    def test_an_english_waiver_still_drops_the_skill(self):
        jd = '要求：Python和SQL。\nJava is not required.'
        self.assertEqual(engine.extract_keywords_from_text(jd, strict=True)['technical_skills'], {'python', 'sql'})

    def test_a_pasted_cv_is_accepted(self):
        from backend.resume_parser import extract_text_from_paste
        for cv in ('负责数据分析和报表制作，熟练使用Python和SQL。' * 4, 'データ分析とレポート作成を担当。PythonとSQLを使用。' * 3):
            with self.subTest(cv=cv):
                self.assertEqual(extract_text_from_paste(cv), (cv, None))
        for short in ('熟练使用Python和SQL', 'Python SQL Tableau'):
            self.assertIn('too short', extract_text_from_paste(short)[1])

    def test_and_is_not_read_as_or(self):
        for jd, choices in (('CIMA와 ACCA 필수', []), ('需要CIMA和ACCA', []),
                            *((f'CIMA{word}ACCA', [frozenset({'cima', 'acca'})]) for word in ('或', '或者', 'または', '또는'))):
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

    def test_a_cv_scores_the_same_when_its_skills_wrap(self):
        jd = 'Data scientist. Requirements: Python, SQL, machine learning, project management and Kubernetes.'
        cv = 'Data scientist. Built {} models in Python and SQL. Led {} for two teams.'
        for skills in (('machine learning', 'project management'), ('machine\nlearning', 'project\nmanagement')):
            with self.subTest(skills=skills):
                self.assertEqual(score(cv.format(*skills), jd)['overall_score'], 77.8)  # Kubernetes is missing

    def test_neighbouring_list_items_do_not_make_a_skill(self):
        for text, term in (('Time Management\nAccounts Payable', 'management accounts'),
                           ('Team Management\nAccounts', 'management accounts'),
                           ('Operated the milling machine\nlearning new skills', 'machine learning'),
                           ('using a sewing machine\nlearning quickly', 'machine learning'), ('used the sewing machine\nlearning patterns', 'machine learning'),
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

    def test_a_denial_does_not_reach_over_a_wrap(self):
        # "No formal project management" is denied; the rest of that line is not, as when nothing wraps.
        self.assertEqual(self.found('No formal project\nmanagement, Python, SQL'), {'python', 'sql'})
        self.assertEqual(self.found('No experience with power\nBI, Python'), {'python'})

    def test_spaces_at_the_wrap_make_no_difference(self):
        # "learning Python" alone is a skill still being learned; after "machine" it is not.
        for wrap in ('\n', '\r\n', ' \n', '\n   '):
            with self.subTest(wrap=wrap):
                self.assertEqual(self.found(f'Delivered projects in machine{wrap}learning Python, SQL and Excel daily.'),
                                 {'machine learning', 'python', 'sql', 'excel'})

    def test_advice_covers_a_skill_split_at_the_start_of_a_sentence(self):
        jd = 'Requirements\nYou know tools. AWS\nCertified is used with Jira, Kafka.'
        advice = {item['keyword'] for item in engine.analyze_requirements('Java', jd, score('Java', jd))}
        self.assertEqual(advice, {'aws certified', 'jira', 'kafka'})

    def test_a_skill_still_in_progress_does_not_take_the_line_before(self):
        jd = 'Requirements: Python, SQL, Excel, Tableau and stakeholder management.'
        for cv in ('Skilled in Python, SQL, Excel, Tableau and stakeholder management, with a computer\nscience degree expected June 2027.',
                   'Skilled in Python, SQL, Excel, Tableau, stakeholder management and project\nmanagement (APM qualification in progress)'):
            with self.subTest(cv=cv):
                self.assertEqual(score(cv, jd)['overall_score'], 100)
                self.assertFalse({'computer science', 'project management'} & self.found(cv))

    def test_an_ad_line_keeps_its_own_section(self):
        for jd in ('Analyst\nHalden is a leading consultancy in cloud\ncomputing. You will use Python and SQL daily.\nRequirements\nDocker',
                   'Analyst\nDocker\nTo apply, send a CV that shows project\nmanagement, SQL and Python.'):
            with self.subTest(jd=jd):
                result = score('Docker', jd)
                self.assertEqual(terms(result, 'missing_keywords'), {'python', 'sql'})
                self.assertEqual({item['keyword'] for item in engine.analyze_requirements('Docker', jd, result)}, {'python', 'sql'})
                self.assertEqual({part['keyword'] for part in engine.locate_job_terms(jd, result) if 'keyword' in part}, {'python', 'sql', 'docker'})

    CVS = ('Skilled in Python, SQL, Excel, Tableau and stakeholder management, with a computer science degree expected June 2027.',
           'Led customer service with Microsoft Office and Power BI, stakeholder management and project management (APM qualification in progress).',
           'Have not yet used Terraform, machine learning or data analysis tools; built REST APIs in Java with unit testing and Docker.',
           'No formal project management, Python, SQL. Learning machine learning. AWS Certified Solutions Architect expected March 2027, Excel and account management.',
           '熟练使用Python和SQL machine learning 项目。负责project management，BSc Computer Science in progress，用Tableau。')
    ADS = ('Data Engineer\nHalden is a leading consultancy in cloud computing. You will use Python and SQL daily with machine learning.\n'
           'Requirements\nDocker, Excel, project management and stakeholder management. Jenkins is not required but power BI is.\n'
           'Desirable\nCustomer service and Google Cloud.\nTo apply, send a CV that shows project management, SQL and Python.',
           'Accountant. We need management accounts, financial reporting and Sage 50. Apply by email with project management and SQL examples. '
           'Machine learning is not required. Penetration testing with unit testing experience.')

    def test_joining_lines_never_loses_a_skill_at_any_width(self):
        for strict, texts in ((False, self.CVS), (True, self.ADS)):
            for text in texts:
                for width in range(25, 111):
                    wrapped = '\n'.join(textwrap.fill(line, width, break_on_hyphens=False) for line in text.split('\n'))
                    joined = engine.extract_keywords_from_text(wrapped, strict=strict)
                    with mock.patch.object(engine, '_wrapped_breaks', return_value=[]):
                        apart = engine.extract_keywords_from_text(wrapped, strict=strict)
                    for category in SKILLS:
                        with self.subTest(text=text[:30], width=width, category=category):
                            lost = apart[category] - joined[category]
                            # An ad's "testing" is rightly covered once "penetration testing" is joined.
                            lost = {term for term in lost if not (strict and any(f' {term}' in longer for longer in joined[category]))}
                            self.assertEqual(lost, set())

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
                self.assertEqual(len(engine._fold_scripts(jd)), len(jd))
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
