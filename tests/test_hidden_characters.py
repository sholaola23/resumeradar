"""Hidden characters inside words (#212) and Chinese or Japanese job ads (#215).

A zero-width space or soft hyphen inside a skill hid it from the score, and a
job ad written without spaces was refused as too short. Every CV and job ad
here is made up.
"""
import io
import json
import os
import random
import time
import unittest
from unittest.mock import patch

from docx import Document

with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    import app as product

from backend import clinic, keyword_engine as engine
from backend.hidden_characters import without_hidden

ZERO_WIDTH_SPACE, SOFT_HYPHEN, JOINER, BYTE_ORDER_MARK = '\u200b', '\u00ad', '\u200d', '\ufeff'
HIDDEN = (ZERO_WIDTH_SPACE, SOFT_HYPHEN, JOINER, BYTE_ORDER_MARK, '\u200c', '\u200e', '\u200f', '\u2060', '\u202a')
CV = ('Sam Example\nExperience\nBuilt reports and services for a retail team of twelve people.\n'
      'Skills\nMachine learning, TypeScript, Kubernetes and Python\nEducation\nBSc Mathematics, 2019')
JOB = 'We need a developer who knows machine learning, TypeScript, Kubernetes and Python to join our small team.'
CHINESE_JOB = '我们正在招聘一名后端工程师，负责开发和维护公司的核心服务。要求熟练使用Python和Kubernetes，了解SQL，有良好的沟通能力。'
JAPANESE_JOB = 'バックエンドエンジニアを募集しています。PythonとKubernetesを使った開発経験があり、SQLの知識をお持ちの方を歓迎します。'
LISTED = engine.TECHNICAL_SKILLS | engine.SOFT_SKILLS | engine.CERTIFICATIONS


def skills(text):
    found = engine.extract_keywords_from_text(text)
    return {term for terms in found.values() for term in terms}


def broken(text, char):
    """`text` with `char` inside every word."""
    return ' '.join(word[:len(word) // 2] + char + word[len(word) // 2:] for word in text.split(' '))


class WithoutHiddenTests(unittest.TestCase):
    def test_every_listed_skill_is_whole_again(self):
        for char in HIDDEN:
            for term in sorted(engine.TECHNICAL_SKILLS | engine.SOFT_SKILLS | engine.CERTIFICATIONS):
                for written in (term, term.title(), term.upper()):
                    for at in range(1, len(written)):
                        text = written[:at] + char + written[at:]
                        with self.subTest(text=ascii(text)):
                            self.assertEqual(without_hidden(text), written)

    def test_a_character_between_every_letter(self):
        for word in ('Kubernetes', 'JavaScript', 'PostgreSQL', 'Excellent', 'stakeholder', 'development'):
            for char in (ZERO_WIDTH_SPACE, JOINER):
                with self.subTest(word=word):
                    self.assertEqual(without_hidden(char.join(word)), word)

    def test_two_skills_with_only_a_hidden_character_between_them_both_count(self):
        names = ['Python', 'SQL', 'TypeScript', 'JavaScript', 'Kubernetes', 'Docker', 'C++', 'C#', 'Node.js', '.NET', 'AWS']
        words = ['developer', 'Developer', 'DEVELOPER', 'and', 'Experience', '2019', 'разработчик', 'έμπειρος']
        for char in HIDDEN:
            for left in names:
                for right in names + words:
                    if left != right:
                        with self.subTest(left=left, right=right, char=ascii(char)):
                            self.assertLessEqual(skills(f'{left} {right}'), skills(without_hidden(left + char + right)))
                            self.assertLessEqual(skills(f'{right} {left}'), skills(without_hidden(right + char + left)))

    def test_what_comes_out(self):
        for text, expected in {
            'Python\u200bExperienced': 'Python Experienced',
            'Excel\u00adlent': 'Excellent',
            'Java\u200bScript\u200bReact': 'JavaScript React',
            'Power BI\u200bMachine Learning\u200bExcel, SQL': 'Power BI Machine Learning Excel, SQL',
            'Python\u200bR\u200bSQL': 'Python R SQL',
            'R\u200bunning R\u200be\u200bact': 'Running React',
            'Python\u200bdeveloper with python\u200bexperience': 'Python developer with python experience',
            'SQL\u200bDEVELOPER': 'SQL DEVELOPER',
            'Python\u00adbased': 'Python-based',
            'API\u200bs for cli\u00aden\u00adts': 'APIs for clients',
            'Go\u200bals and re\u00adstored': 'Goals and restored',
            'Python\u200bразработчик': 'Python разработчик',
            'разра\u200bботчик': 'разработчик',
            '2019\u200b2023': '2019 2023',
            'BSc Mathematics\u200b2019': 'BSc Mathematics 2019',
            '1\u200b200 users': '1200 users',
            'google ads\u200band gcp\u200bExperience with\u200baz-104': 'google ads and gcp Experience with az-104',
            'Python\u200b3': 'Python 3',
            'Project\u200bManagement': 'Project Management',
            'problem\u00adsolving': 'problem-solving',
            '2019\u00ad2023': '2019-2023',
            '2019 \u00ad 2023': '2019 - 2023',
            'machine \u200b learning': 'machine learning',
            'machine\u200b learning': 'machine learning',
            'CI\u200b/CD, Node\u200b.js, engineer.\u200bPython': 'CI/CD, Node.js, engineer. Python',
            '\ufeffSam Example': 'Sam Example',
            'McDon\u200bald': 'McDonald',
            '使用Type\u200bScript和\u200bSQL': '使用TypeScript和SQL',
            '没\u200b有Java经验': '没有Java经验',
        }.items():
            with self.subTest(text=ascii(text)):
                self.assertEqual(without_hidden(text), expected)

    def test_a_row_of_tags_loses_nothing(self):
        """Every skill counted with the hidden characters left in still counts."""
        rng = random.Random(225)
        rows = [[style(term) for term in rng.sample(sorted(LISTED), 6)] for style in (str.title, str.upper) for _ in range(150)]
        rows += [['Project Management', 'Customer Service', 'Data Entry', 'Stock Control', 'Record Keeping'],
                 ['Teaching', 'Customer care'], ['Customer care', 'Teaching'], ['Figma Pro', 'Care plans', 'Teaching'],
                 ['Assessment for learning', 'CRM'], ['AZ-400', '18th edition'], ['R&D', 'Python']]
        for row in rows:
            text = ZERO_WIDTH_SPACE.join(row)
            self.assertLessEqual(skills(text), skills(without_hidden(text)), row)

    def test_a_hyphenated_ordinary_word_is_not_a_skill(self):
        for word in ('re|act|ed', 're|dis|tri|bu|tion', 'ex|press|ing', 'tri|an|gu|lar', 'in|se|cu|ri|ty', 'scal|a|bil|i|ty',
                     'non|com|pli|ance', 'mis|com|mu|ni|ca|tion', 'in|flex|i|bil|i|ty', 'boot|strap|ping', 'EX|PRESS|I|N|G'):
            for char in (SOFT_HYPHEN, ZERO_WIDTH_SPACE):
                text = f"We {word.replace('|', char)} it"
                self.assertEqual(skills(without_hidden(text)), skills(text), ascii(text))

    def test_a_soft_hyphen_people_see_as_a_hyphen(self):
        """In some PDFs the hyphen in "self-motivated" is a soft hyphen."""
        terms = [term for term in sorted(LISTED) if '-' in term]
        self.assertGreater(len(terms), 10)
        for term in terms:
            for word in (term, term.title(), term.upper()):
                text = f"Used {word.replace('-', SOFT_HYPHEN)} daily"
                self.assertEqual(skills(without_hidden(text)), skills(f'Used {word} daily'), ascii(text))

    def test_a_linking_word_beside_a_skill_stays_a_word(self):
        for text, out in (('with|aws', 'with aws'), ('aws|and', 'aws and'), ('using|css', 'using css'), ('AWS|with', 'AWS with')):
            self.assertEqual(without_hidden(text.replace('|', ZERO_WIDTH_SPACE)), out)

    def test_no_skill_is_lost_from_random_rows(self):
        """Listed skills, degrees, unlisted words, single letters, numbers and years, in
        any order. Left out are the losses the PR for #212 names: R and Go,
        lower-case skills of three letters or fewer, and a tag that makes
        another listed word with the letter beside it, as "C|Rest" makes CREST. "Excel in" reads as the verb."""
        named = {'r', 'go', 'excel', 'rest', 'print-ready artwork', 'unit testing', 'objective-c', 'p&l'}
        terms = sorted(term for term in LISTED if len(term) > 1 and term != 'scrum')   # "Scrum Masters" is a job
        degrees = ('Bachelors Masters LLB LLM BEng MEng BTech BCom BSc MSc BA MBA MEd MPhil PhD Ph.D. B.Sc. M.Sc. '
                   'Hons Postgraduate Degree Master\u2019s Bachelor\u2019s').split()
        others = degrees + ('Experienced Leeds with and using Senior developer team 2019 2022 Lead for in Teaching Sales '
                  'B C X 3 12 365 5+ ( ) / & : NHS UK the').split() + ['Figma Pro', 'R&D', 'manager\u2019s']
        rng = random.Random(212)
        for _ in range(3_000):
            row = ''
            for _ in range(rng.randint(2, 7)):
                term = rng.choice(terms)
                # "C|lean" is one word, so no lower-case skill comes after a single letter.
                lower = len(term) > 3 and not row[-1:].isupper()
                style = rng.choice((str.title, str.upper, str) if lower else (str.title, str.upper))
                between = rng.choice(HIDDEN[:4]) + rng.choice(('', '', ' ')) if rng.random() < .8 else ', '
                row += (between if row else '') + (style(term) if rng.random() < .6 else rng.choice(others))
            self.assertLessEqual(skills(row) - named, skills(without_hidden(row)), ascii(row))

    def test_a_tag_that_is_one_letter_and_a_skill_before_a_year(self):
        for text, out in (('C|C++|Python', 'C C++ Python'), ('Java|C|SQL', 'Java C SQL'), ('SQL|C', 'SQL C'),
                          ('R|French', 'R French'), ('B|Eng Physics', 'BEng Physics'), ('M|Phil', 'MPhil'),
                          ('MANAGER|S', 'MANAGERS'), ('C|lean', 'Clean'), ('API|s', 'APIs'),
                          ('SOC 2|2022', 'SOC 2 2022'), ('Key Stage 2|2019', 'Key Stage 2 2019'), ('EC2|2019', 'EC2 2019')):
            self.assertEqual(without_hidden(text.replace('|', ZERO_WIDTH_SPACE)), out)

    def test_a_degree_beside_an_ordinary_word(self):
        self.assertEqual(without_hidden('MA\u00adJOR'), 'MAJOR')
        self.assertEqual(without_hidden('MA\u00adSQL'), 'MA-SQL')
        for text, out in (('Leeds|Masters|History', 'Leeds Masters History'), ('Leeds|LLB', 'Leeds LLB'),
                          ('BEng|in', 'BEng in'), ('Leeds|Hons', 'Leeds Hons'), ('MA|History', 'MA History'), ('Master\u2019s|History', 'Master\u2019s History'), ('Master\u2019s|3', 'Master\u2019s 3'),
                          ('med|ical', 'medical'), ('Med|ical', 'Medical'), ('Hon|est', 'Honest')):
            self.assertEqual(without_hidden(text.replace('|', ZERO_WIDTH_SPACE)), out)

    def test_a_name_in_none_of_the_lists_is_kept(self):
        """The matcher counts more spellings than are listed: "Reconciliation" for
        reconciliations, "AML" for anti-money laundering. Each of these was lost (QA, 29 Dec 2026)."""
        for text in ('University of Leeds|BA (Hons) History', 'Leeds|Communications|Newsletters', 'Leeds|Reconciliation|Invoices',
                     'AML|Sanctions', 'DBS|Enhanced', 'Leeds|Negotiating', 'Presentations|Leeds', 'of|launching', 'LEEDS|DEGREES',
                     'Doctoral|Leeds', 'Illustrator|a designer', 'Men\u2019s|managerial', 'R&D|Sanctions', 'in|sql', 'in|t-sql', 'a|launching'):
            for char in HIDDEN:
                raw = text.replace('|', char)
                self.assertTrue(skills(raw), ascii(raw))
                self.assertLessEqual(skills(raw), skills(without_hidden(raw)), ascii(raw))

    def test_every_spelling_the_matcher_counts_is_kept(self):
        """Word forms and aliases of every term, in rows with ordinary words and in any case."""
        forms = {spelling for term in LISTED | engine.ACTION_VERBS for spelling in (term, term + 's', term + 'ing', term + 'ed')}
        forms |= {alias for aliases in engine.TERM_ALIASES.values() for alias in aliases if alias.replace(' ', '').isalpha()}
        # Left out, and named in the PR: pieces that also end ordinary words, and R and Go.
        forms = sorted(form for form in forms if len(form) > 2 and form not in ('led', 'rds', 'scrum'))
        words = 'Leeds invoices Newsletters of in the WAREHOUSE Saturday BA\u00a0(Hons) 2019 our HISTORY enhanced'.split()
        rng = random.Random(1)
        for _ in range(1_500):
            row = [rng.choice((str.title, str.upper, str))(rng.choice(forms)) if rng.random() < .5 else rng.choice(words)
                   for _ in range(rng.randint(2, 5))]
            text = rng.choice(HIDDEN).join(row)
            self.assertLessEqual(skills(text) - {'r', 'go', 'excel'}, skills(without_hidden(text)), ascii(text))

    def test_a_range_written_with_a_soft_hyphen_is_not_one_number(self):
        for text, out in (('managed 10|20 staff', 'managed 10-20 staff'), ('£10|20k', '£10-20k'), ('1.5|2.5 years', '1.5-2.5 years'),
                          ('07700|900|123', '07700900123'), ('020|794 6095', '020794 6095'), ('123|456|789', '123456789')):
            self.assertEqual(without_hidden(text.replace('|', SOFT_HYPHEN)), out)

    def test_the_end_of_an_ordinary_word_is_not_a_name(self):
        for text in ('clien|ts', 'schedu|led', 'rewa|rds', 'YOU|R', 'c|lean', 'sens|ai', 'ninj|as'):
            self.assertEqual(without_hidden(text.replace('|', ZERO_WIDTH_SPACE)), text.replace('|', ''))

    def test_a_beginning_that_makes_another_word_is_joined(self):
        for text in ('mis|managed', 're|launched', 'under|developed', 'un|rest', 'manager|ial'):
            self.assertEqual(without_hidden(text.replace('|', SOFT_HYPHEN)), text.replace('|', ''))

    def test_assessment_for_learning_is_not_a_plan_to_learn(self):
        self.assertLessEqual({'assessment for learning', 'crm'}, skills('Assessment for learning CRM'))
        self.assertNotIn('crm', skills('Currently learning CRM'))

    def test_languages_and_emoji_that_need_them_keep_them(self):
        for text in ('می\u200cخواهم', 'क्\u200dष', 'ภาษา\u200bไทย', '👩\u200d💻', '👩🏽\u200d💻', '❤️\u200d🔥'):
            with self.subTest(text=ascii(text)):
                self.assertEqual(without_hidden(text), text)
        self.assertEqual(without_hidden('می\u200cخواهم Type\u200cScript'), 'می\u200cخواهم TypeScript')

    def test_text_without_them_is_untouched(self):
        for text in (CV, JOB, CHINESE_JOB, JAPANESE_JOB, 'a  b\r\n\r\n\n c', 'naïve café: 5–7 “years”', ''):
            self.assertIs(without_hidden(text), text)

    def test_nothing_visible_is_ever_lost(self):
        seen = random.Random(212)
        parts = ['Python', 'SQL', 'lent', 'Excel', ' ', '\n', '.', ',', '和', 'م', '👩', '2019', '-', '/', 'R', *HIDDEN]
        for _ in range(3000):
            text = ''.join(seen.choices(parts, k=12))
            out = without_hidden(text)
            bare = [c for c in text if c not in HIDDEN and not c.isspace() and c != '-']
            self.assertEqual([c for c in out if c not in HIDDEN and not c.isspace() and c != '-'], bare, ascii(text))
            self.assertEqual(without_hidden(out), out, ascii(text))

    def test_the_largest_texts_are_quick(self):
        for text in ('a\u200b' * 25_000, 'Python\u200b' * 7_000, '\u200b' * 50_000, 'a' * 50_000 + '\u200b',
                     'Leeds\u200bCommunications ' * 2_200, 'م\u200b' * 25_000, ' \u200b' * 25_000, '\u200bم' * 25_000):
            start = time.process_time()
            without_hidden(text)
            self.assertLess(time.process_time() - start, 2, ascii(text[:8]))


class ScanRouteTests(unittest.TestCase):
    def setUp(self):
        product.app.config['TESTING'] = True
        product.limiter.enabled = False
        self.addCleanup(setattr, product.limiter, 'enabled', True)
        self.ai = patch.object(product, 'get_ai_suggestions', return_value={"summary": "ok"}).start()
        self.addCleanup(patch.stopall)
        self.client = product.app.test_client()

    def scan(self, job, cv=None, file=None):
        data = {'job_description': job}
        if file:
            data['resume_file'] = (io.BytesIO(file), 'cv.docx')
        else:
            data['resume_text'] = cv or CV
        response = self.client.post('/api/scan', data=data, content_type='multipart/form-data')
        return response.status_code, response.get_json()

    def test_hidden_characters_change_nothing(self):
        _, plain = self.scan(JOB)
        self.assertEqual(plain['missing_keywords'].get('technical_skills', []), [])
        for char in (ZERO_WIDTH_SPACE, SOFT_HYPHEN, JOINER, BYTE_ORDER_MARK):
            for name, job, cv in (('cv', JOB, broken(CV, char)), ('job', broken(JOB, char), CV)):
                with self.subTest(char=ascii(char), where=name):
                    _, result = self.scan(job, cv)
                    for key in ('match_score', 'matched_keywords', 'missing_keywords', 'job_description_view',
                                'match_evidence', 'priority_recommendations', 'resume_text', 'resume_word_count'):
                        self.assertEqual(result[key], plain[key], key)
                    cv_sent, job_sent = self.ai.call_args.args[:2]
                    self.assertEqual((cv_sent, job_sent), (plain['resume_text'], JOB))

    def test_an_uploaded_file_scores_like_the_same_text_pasted(self):
        def word_file(text):
            document, out = Document(), io.BytesIO()
            for line in text.split('\n'):
                document.add_paragraph(line)
            document.save(out)
            return out.getvalue()
        _, plain = self.scan(JOB, file=word_file(CV))
        _, result = self.scan(JOB, file=word_file(broken(CV, ZERO_WIDTH_SPACE) + '\n\u200b\n\u200b\n\u200b'))
        for key in ('match_score', 'matched_keywords', 'resume_text', 'resume_word_count'):
            self.assertEqual(result[key], plain[key], key)

    def test_a_chinese_or_japanese_job_ad_is_scanned(self):
        for job in (CHINESE_JOB, JAPANESE_JOB):
            with self.subTest(job=job[:8]):
                self.assertLess(len(job.split()), 10)
                status, result = self.scan(job)
                self.assertEqual(status, 200, result)
                self.assertLessEqual({'python', 'kubernetes'}, set(result['matched_keywords']['technical_skills']))
                self.assertIn('sql', result['missing_keywords']['technical_skills'])

    def test_a_short_job_ad_is_still_refused(self):
        for job in ('招聘后端工程师', '一二三四五六七八九十一二三四五六七八', 'One two three four five six seven eight nine',
                    'Python \u200b \u200b \u200b \u200b \u200b \u200b \u200b \u200b \u200b \u200b developer'):
            with self.subTest(job=job[:8]):
                status, result = self.scan(job)
                self.assertEqual(status, 400)
                self.assertIn('too short', result['error'])

    def test_the_limits_still_hold(self):
        status, result = self.scan('word ' * 5_000)
        self.assertEqual((status, result['error']), (400, product.JOB_DESCRIPTION_TOO_LONG_MESSAGE))
        status, result = self.scan(JOB, 'a\u200b' * 26_000)
        self.assertEqual((status, result['error']), (400, product.RESUME_TEXT_TOO_LONG_MESSAGE))

    def test_the_cover_letter_takes_the_same_job_ads(self):
        with patch.object(product, 'generate_cover_letter', return_value={'cover_letter': 'Dear team'}) as write:
            for job, sent in ((CHINESE_JOB, CHINESE_JOB), (JAPANESE_JOB, JAPANESE_JOB), (broken(JOB, ZERO_WIDTH_SPACE), JOB)):
                response = self.client.post('/api/generate/cover-letter', json={'resume_text': CV, 'job_description': job})
                self.assertEqual(response.status_code, 200, response.get_json())
                self.assertEqual(write.call_args.args[1], sent)
            response = self.client.post('/api/generate/cover-letter', json={'resume_text': CV, 'job_description': '招聘工程师'})
            self.assertEqual(response.status_code, 400)


if __name__ == '__main__':
    unittest.main()
