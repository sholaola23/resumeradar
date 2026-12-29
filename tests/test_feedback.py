"""'Was this useful?' feedback: what is stored, what is refused, who can read it."""
import json
import os
import re
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import with an empty environment and no .env, so no real service is touched.
with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    from app import app, limiter  # noqa: E402
from backend import feedback, funnel_metrics  # noqa: E402

ORIGIN = {'Origin': 'https://resumeradar.sholastechnotes.com'}


class MemoryRedis:
    """Just enough Redis for feedback lists and funnel counters."""

    def __init__(self):
        self.lists = {}
        self.hashes = {}
        self.expiries = {}

    def llen(self, key):
        return len(self.lists.get(key, []))

    def rpush(self, key, value):
        self.lists.setdefault(key, []).append(value)

    def lrange(self, key, start, end):
        return list(self.lists.get(key, []))

    def expire(self, key, seconds):
        self.expiries[key] = seconds
        return self

    def pipeline(self, transaction=True):
        return self

    def hincrby(self, key, field, amount):
        bucket = self.hashes.setdefault(key, {})
        bucket[field] = str(int(bucket.get(field, 0)) + amount)
        return self

    def hset(self, key, mapping):
        self.hashes.setdefault(key, {}).update({k: str(v) for k, v in mapping.items()})
        return self

    def hsetnx(self, key, field, value):
        self.hashes.setdefault(key, {}).setdefault(field, str(value))
        return self

    def hgetall(self, key):
        return self.hashes.get(key, {}).copy()

    def execute(self):
        return []


class FeedbackTestCase(unittest.TestCase):
    def setUp(self):
        self.redis = MemoryRedis()
        feedback.init(self.redis)
        funnel_metrics.init(self.redis)
        self.addCleanup(feedback.init, None)
        self.addCleanup(funnel_metrics.init, None)
        limiter.reset()
        self.client = app.test_client()

    def stored(self):
        return [json.loads(raw) for items in self.redis.lists.values() for raw in items]

    def post(self, body, headers=ORIGIN):
        return self.client.post('/api/feedback', json=body, headers=headers)


class CleanCommentTests(unittest.TestCase):
    def test_contact_details_are_removed(self):
        cases = {
            'Email me at jane.doe@example.com please': 'jane.doe',
            'Call +44 7700 900123 any time': '7700',
            'Ring (020) 7946-0958': '7946',
            'See https://linkedin.com/in/jane-doe for more': 'linkedin',
            'my site is www.janedoe.dev': 'janedoe',
            'find me at linkedin.com/in/qa-person': 'qa-person',
            'code on github.com/janedoe': 'janedoe',
            'portfolio: janedoe.dev': 'janedoe',
            'old files at ftp://files.example.org/cv': 'files.example',
            'see JaneDoe.co.uk.': 'JaneDoe',
            'blog jane-doe.blog today': 'jane-doe',
            'see janedoe.net': 'janedoe',
            'portfolio JANEDOE.NET': 'JANEDOE',
            'im on jane.pro': 'jane.pro',
            'my site jane.design': 'jane.design',
            'shop at janes.studio or janedoe.photography': 'janes',
            'see Jane.Net or JaneDoe.Com': 'Jane',
            'Jane.Me': 'Jane',
            'JaneDoe.Page and JaneDoe.Blog': 'JaneDoe',
            'JaneDoe.Studio': 'JaneDoe',
            'Jane.Ng or Jane.Ly': 'Jane',
            'full-width janedoe.\uff43\uff4f\uff4d': 'janedoe',
            'mail jane\uff20example.com': 'jane',
            'see janedoe.\u043c\u0435': 'janedoe',
            'see J\u0430ne.me': 'ne.me',
            'punycode janedoe.xn--p1ai': 'janedoe',
            'ideographic jane\u3002dev': 'jane',
            '(see janedoe.dev).': 'janedoe',
            'site:jane.io': 'jane',
            '_janedoe.dev_ and janedoe.dev_ and janedoe.dev_thanks': 'janedoe',
            'Node.js/janedoe.dev': 'janedoe',
            'next.js/linkedin.com/in/jane': 'jane',
            'see janedoe.\u092d\u093e\u0930\u0924': 'janedoe',
            'see janedoe.\u09ac\u09be\u0982\u09b2\u09be': 'janedoe',
            'see janedoe.\u0b87\u0ba8\u0bcd\u0ba4\u0bbf\u0baf\u0bbe': '\u0bbe',
        }
        for text, leaked in cases.items():
            with self.subTest(text=text):
                cleaned = feedback.clean_comment(text)
                self.assertNotIn(leaked, cleaned)
                self.assertIn('[removed]', cleaned)

    def test_ordinary_comments_are_kept_word_for_word(self):
        text = 'On 2026-11-19 the 3 missing keywords were spot on. Scored 62 then 81 then 90.'
        self.assertEqual(feedback.clean_comment(text), text)

    def test_tech_names_and_ordinary_dots_are_kept(self):
        for text in ('Great for Node.js and Next.js roles.', 'Vue.js, Express.js and ASP.NET listed.',
                     'Node.js/Express was matched.', 'Scored 3.5 then 4.0, e.g. better.',
                     'Python 3.11 and v2.0 came up.', 'ASP.NET is great', 'VB.NET and .NET Core too.',
                     'Socket.io was found.', 'My M.Sc and B.Eng were matched.', 'snake_case and my_var.',
                     'e.g. it was quick, i.e. 18 seconds.', 'Release v1.2.3 noted.',
                     'Three.js, D3.js and Chart.JS matched.'):
            with self.subTest(text=text):
                self.assertEqual(feedback.clean_comment(text), text)

    def test_phone_numbers_are_removed_however_they_are_written(self):
        # Made-up numbers: Ofcom's drama ranges, 555 numbers and runs of digits.
        numbers = (
            '07700/900/123', '07700,900,123', '07700, 900, 123', '07700 - 900 - 123', '07700 \u2013 900 \u2013 123',
            '07700\u2014900\u2014123', '07700\u2011900\u2011123', '07700\u2212900\u2212123', '07700_900_123',
            '07700 / 900 / 123', '07700|900|123', '07700\u00b7900\u00b7123', '07700*900*123', '07700~900~123',
            '07700\\900\\123', '07700\u200b900\u200b123', '07700 \u2022 900 \u2022 123', '07700/900/123.',
            '07700:900:123', '07700=900=123', '07700;900;123', "07700'900'123", '07700\u2026900\u2026123', '07700 \u2192 900 \u2192 123',
            '0\ufe0f\u20e37\ufe0f\u20e37\ufe0f\u20e30\ufe0f\u20e30\ufe0f\u20e39\ufe0f\u20e30\ufe0f\u20e30\ufe0f\u20e31\ufe0f\u20e32\ufe0f\u20e33\ufe0f\u20e3',
            '+44/7700/900/123', '+44 (0) 7700 \u2013 900 \u2013 123', '+44, 7700, 900, 123', '+65/9123/4567', '+6591234567',
            '07700-90.01/23', '0770 \u2013 09.00 \u2013 123',
            '020/7946/0958', '020 \u2013 7946 \u2013 0958', '06/12/34/56/78', '06 - 12 - 34 - 56 - 78',
            '7700/900/123', '7700 \u2013 900 \u2013 123', '555\u2013123\u20134567', '(555)/123/4567', '(9123) 4567', '\u0660\u0667\u0667\u0660\u0660/\u0669\u0660\u0660/\u0661\u0662\u0663',
            '91234550', '91234500', '555,123,4567',
            '91234567', '9123 4567', '9123-4567', '9123\u20134567', '9123 - 4567', '9123/4567', '9123.4567',
        )
        for number in numbers:
            for before, after in (('Please ring ', ' after six'), ('Good. ', ''), ('Me: ', ', thanks'), ('(', ')')):
                text = before + number + after
                with self.subTest(text=text):
                    cleaned = feedback.clean_comment(text)
                    self.assertIn('[removed]', cleaned)
                    self.assertNotRegex(cleaned, r'\d')

    def test_short_numbers_go_after_a_phone_word(self):
        for text in ('Call 555-1234', 'text me on 555 1234', 'My number is 555\u20131234', 'Mobile: 5551234',
                     'phone 91 23 45 67', 'WhatsApp 912 34 567', 'tel.5551234', 'Tel91234567',
                     'Phone: 5551250', 'My mobile is 5551200', 'Phone 555 1234 people', '9123 4567 people have my number'):
            with self.subTest(text=text):
                self.assertNotRegex(feedback.clean_comment(text), r'\d')

    def test_a_phone_number_after_a_price_time_or_standard(self):
        for before in ('I paid \u00a320. ', 'Paid \u00a345 - ', 'ISO 9001 ', 'Paid \u00a345,000, ', '62/100, ', 'Call after 6pm on ',
                       'Ring after 6: ', 'Scored 62, 75, 81. '):
            for number in ('555/123/4567', '7700/900/123', '9123 4567', '07700/900/123'):
                with self.subTest(text=before + number):
                    cleaned = feedback.clean_comment(before + number)
                    # A plain figure right beside it may go too, but nothing of the number stays.
                    self.assertTrue(cleaned.endswith('[removed]'), cleaned)
                    self.assertTrue(before.startswith(cleaned[:-len('[removed]')]), cleaned)
        self.assertEqual(feedback.clean_comment('Call after 6pm on 555 1234'), 'Call after 6pm on [removed]')

    def test_ms_is_a_person_unless_it_is_a_time_or_an_exam(self):
        for text, expected in {
            'Great tool. 91234567 Ms Jane Doe': 'Great tool. [removed] Ms Jane Doe',
            'Call Ms 9123 4567': 'Call Ms [removed]',
            'Text Ms 555 1234': 'Text Ms [removed]',
            'Phone Ms 555-1234': 'Phone Ms [removed]',
            'Call Ms 912/345/678': 'Call Ms [removed]',
            'Call MS 9123 4567': 'Call MS [removed]',
            'It took 12345678 ms': 'It took 12345678 ms',
            'MS-900/500/102 were found': 'MS-900/500/102 were found',
        }.items():
            with self.subTest(text=text):
                self.assertEqual(feedback.clean_comment(text), expected)

    def test_links_with_a_long_number_go_whole(self):
        for text in ('linkedin.com/in/jane-07700900123', 'jane2019.07700900123.com', 'jane.07700900123@example.com'):
            with self.subTest(text=text):
                self.assertEqual(feedback.clean_comment('see ' + text), 'see [removed]')

    def test_a_phone_number_beside_a_link_or_email(self):
        for text in ('jane_smith0123456789@163.com', 'jane_smith_010190@163.com', 'janedoe.dev.+44 7700 900123',
                     'jane-smith.com.(555) 123-4567', 'janedoe.dev-+44 7700 900123', 'janedoe.dev.07700 900123',
                     'janedoe.dev/07700/900/123', '07700 900123/janedoe.dev', '07700 900123.janedoe.dev',
                     '+44 7700 900123@janedoe.dev', 'www.janedoe.dev,07700,900,123'):
            with self.subTest(text=text):
                cleaned = feedback.clean_comment('My site is ' + text)
                self.assertTrue(cleaned.startswith('My site is [removed]'), cleaned)
                self.assertNotRegex(cleaned[len('My site is '):].replace('[removed]', ''), r'[a-z\d]')

    def test_the_base_rules_are_always_covered(self):
        import random
        base_rule = re.compile(r"\+?\(?\d(?:[\s().-]{0,2}\d){8,}")

        def base_rules(text):  # links, then plain phone numbers
            words = []
            for word in text.split():
                start, end = feedback._link_span(word) or (len(word), len(word))
                words.append(word if start == end else word[:start] + '[removed]' + word[end:])
            return base_rule.sub('[removed]', ' '.join(words))

        parts = ['jane_smith', 'janedoe.dev', 'jane-smith.com', 'www.jane.me', 'linkedin.com/in/jane', '@163.com', '@example.com',
                 '0123456789', '010190', '07700', '900123', '900', '123', '+44', '(555)', '4567', '2019', 'https://', 'Node.js',
                 '.', '-', '_', '/', ',', ' ', ' ', ' - ', '\u2013', '(', ')', '+', ':', 'call', 'hello', '\u00a320']
        pick = random.Random(20261229)
        for _ in range(6000):
            text = ' '.join(''.join(pick.choice(parts) for _ in range(pick.randint(2, 9))).split())
            before = iter(re.sub(r'[\W_]', '', base_rules(text).replace('[removed]', '')))
            after = re.sub(r'[\W_]', '', feedback.clean_comment(text).replace('[removed]', ''))
            with self.subTest(text=text):
                self.assertTrue(all(ch in before for ch in after), (base_rules(text), feedback.clean_comment(text)))

    def test_two_phone_numbers_both_go(self):
        for text in ('07700/900/123, 07700/900/124', '07700 900123 or 07700/900/124', '9123 4567 / 8123 4567',
                     '07700\u2013900\u2013123 / 020\u20137946\u20130958', '91234567, 81234567',
                     '09:30 07700/900/123', '19/11/2026 07700/900/123', '09:30 06/12/34/56/78', '07700 900 123.Thanks', '9123 4567.Thanks'):
            with self.subTest(text=text):
                self.assertNotRegex(re.sub(r'19/11|09:30', '', feedback.clean_comment(text)), r'\d')

    def test_ordinary_numbers_are_kept_word_for_word(self):
        for text in (
            'I worked there 2019-2023, then 2023\u20132025.', 'Jobs in 2019, 2020, 2021 and 2022.', '2019/2020/2021 were missed.',
            'It read 2019 \u2013 2021 \u2013 2023 as one job.', 'My dates 09/2019 \u2013 12/2023 were lost.',
            '01/02/2026 and 03/04/2026, or 19.11.2026', '19/11/2026 \u2013 20/11/2026', '2026/11/19, 2026/11/20', '20261119',
            'Salary \u00a345,000 to \u00a360,000.', 'Salary \u00a345,250 \u2013 \u00a360,750.', '\u00a345,255\u201360,755', '45,000, 50,000, 60,000',
            '45000\u201360000', '45000/60000', '\u00a345255\u201360755', '$120,000/130,000', '1,250,000 jobs', '1250000 people', '10000000 people',
            'Scores 62/100, 71/100, 88/100.', 'Went 62, 75, 81, 90, 95, 100.', '62/75/81/90/95', '62 \u2013 75 \u2013 81 \u2013 90 \u2013 95',
            '3.5/5, 4.0/5, 4.5/5', '85.5%, 90.2%, 92.25%', 'Matched 512, 340 and 275 words.', 'It listed 1200, 1350, 1400 words.',
            'Open 0900-1730, not 0930\u20131715.', 'ISO 27001/9001 was missed.', 'AZ-104/204/305 were found.', 'ISO 9001 2015',
            'C++11/14/17/20 were found.', 'Office 2019/2021', 'It took 12 minutes, 3 tries and 25 clicks.', '1,2,3,4,5,6,7,8,9',
            'The phone view cut off 3 of 10 keywords in 2026.', 'Call centre jobs, 2019\u20132023, were missed.',
            'Call centre pay \u00a328,500\u2013\u00a331,250', 'The number of keywords went 62, 75, 81, 90.', 'CEFR B2, 24/7, 9-5, 80/20',
            'It took 00:18, 00:25, 00:31 and 00:44.', 'Open 09.30 \u2013 17.30, 09:30-17:45', 'phone screen 375 \u2013 1280 px',
            'It read 1234/2345 words.',
            'My dates 01/19 \u2013 12/23, 01/24 \u2013 12/25 were lost', '2017-08 - 2019-09, 2019-10 - 2021-11', 'Open 0900-1730, 0930-1715',
            'The number of matches went 512, 340, 275', 'text was cut at 1024, 768 and 375', 'iso 27001/9001 was missed',
            'az-104/204/305 were found', '02/13/2024 - 05/20/2025', '03/15/2024 10:30', 'Took 00:01:25, 00:02:31', 'ISO standards 9001/27001 missed',
        ):
            with self.subTest(text=text):
                self.assertEqual(feedback.clean_comment(text), text)

    def test_the_base_phone_rule_is_always_covered(self):
        import random
        base_rule = re.compile(r"\+?\(?\d(?:[\s().-]{0,2}\d){8,}")
        pick = random.Random(20261229)
        for _ in range(3000):
            text = ' '.join(''.join(pick.choice('0123456789 ().-/,+\u2013x') for _ in range(40)).split())
            kept = feedback.clean_comment(text).replace('[removed]', '#')
            # Digits the base rule leaves, in order. The other rules only take more away.
            left = iter(re.sub(r'\D', '', base_rule.sub('#', text)))
            with self.subTest(text=text):
                self.assertTrue(all(d in left for d in re.sub(r'\D', '', kept)))

    def test_hostile_input_stays_fast(self):
        import time
        for text in ('\u33c2' * 2000, ('\u33c2' + 'b') * 1000, 'a.' * 1000, 'a' * 2000,
                     'a-' * 1000 + '.com', '1 ' * 1000, ('x.' * 30 + ' ') * 60, 'a@' * 1000,
                     'a.com' + '!' * 1994 + 'a', '1/' * 1000, '0,' * 1000, '1 , ' * 500, 'call ' * 400, '+(' * 1000,
                     '01/01/' * 333, '1,111' * 400, '\u00a31' * 1000, '\u093e' * 2000, ('a.\u093e' * 600)):
            with self.subTest(text=text[:12]):
                started = time.perf_counter()
                cleaned = feedback.clean_comment(text)
                # Linear work finishes in milliseconds; the margin allows slow machines.
                self.assertLess(time.perf_counter() - started, 0.25)
                self.assertLessEqual(len(cleaned), feedback.MAX_COMMENT_CHARS)

    def test_messy_input(self):
        self.assertEqual(feedback.clean_comment('  line one\r\n\tline two\x00\x1b[31m  '), 'line one line two [31m')
        self.assertEqual(len(feedback.clean_comment('a' * 5000)), feedback.MAX_COMMENT_CHARS)
        for junk in (None, 42, ['x'], {'a': 1}, '', '   \n\t '):
            with self.subTest(junk=junk):
                self.assertEqual(feedback.clean_comment(junk), '')


class FeedbackRouteTests(FeedbackTestCase):
    def test_comment_is_stored_with_only_the_allowed_fields(self):
        r = self.post({'useful': True, 'comment': 'Clear and quick.', 'may_quote': True,
                       'journey_id': '12345678-1234-4234-8234-123456789abc', 'email': 'a@b.co',
                       'cv_text': 'ten years at Acme'},
                      headers={**ORIGIN, 'CF-Connecting-IP': '203.0.113.9'})
        self.assertEqual(r.status_code, 200)
        entry, = self.stored()
        self.assertEqual(set(entry), {'date', 'useful', 'comment', 'may_quote'})
        self.assertEqual(entry['comment'], 'Clear and quick.')
        self.assertTrue(entry['useful'])
        self.assertTrue(entry['may_quote'])
        self.assertRegex(entry['date'], r'^\d{4}-\d{2}-\d{2}$')
        everything = json.dumps([self.redis.lists, self.redis.hashes])
        for secret in ('203.0.113.9', '123456781234', 'a@b.co', 'Acme'):
            self.assertNotIn(secret, everything)

    def test_comment_expires_after_90_days_and_is_counted(self):
        self.post({'useful': False, 'comment': 'Too many keywords listed.'})
        key, = self.redis.lists
        self.assertEqual(self.redis.expiries[key], 90 * 86400)
        self.assertEqual(funnel_metrics.get_day()['feedback_comment'], 1)

    def test_a_comment_and_its_end_date_are_written_together(self):
        class Broken(MemoryRedis):
            def pipeline(self, transaction=True):
                return Unsent()

        class Unsent(MemoryRedis):
            def execute(self):
                raise ConnectionError('gone')

        broken = Broken()
        feedback.init(broken)
        self.assertFalse(feedback.save_comment(True, 'hello'))
        self.assertEqual(broken.lists, {})

    def test_may_quote_needs_a_yes_vote_and_a_real_true(self):
        self.post({'useful': False, 'comment': 'Not for me.', 'may_quote': True})
        self.post({'useful': True, 'comment': 'Good.', 'may_quote': 'yes'})
        self.post({'useful': True, 'comment': 'Good.'})
        self.assertEqual([e['may_quote'] for e in self.stored()], [False, False, False])

    def test_bad_requests_store_nothing(self):
        bad = [
            {'comment': 'no vote'},
            {'useful': 'true', 'comment': 'vote is a string'},
            {'useful': 1, 'comment': 'vote is a number'},
            {'useful': True},
            {'useful': True, 'comment': '   '},
            {'useful': True, 'comment': ['list']},
            ['not', 'an', 'object'],
        ]
        for body in bad:
            with self.subTest(body=body):
                self.assertEqual(self.post(body).status_code, 400)
        self.assertEqual(self.client.post('/api/feedback', data='{{{', headers=ORIGIN,
                                          content_type='application/json').status_code, 400)
        self.assertEqual(self.stored(), [])

    def test_other_origins_are_refused(self):
        body = {'useful': True, 'comment': 'Hello'}
        for headers in ({}, {'Origin': 'https://evil.example'},
                        {'Referer': 'https://resumeradar.sholastechnotes.com.evil.example/'}):
            with self.subTest(headers=headers):
                self.assertEqual(self.post(body, headers=headers).status_code, 403)
        self.assertEqual(self.stored(), [])

    def test_daily_cap_and_missing_redis_fail_safely(self):
        for _ in range(feedback.MAX_COMMENTS_PER_DAY):
            self.assertTrue(feedback.save_comment(True, 'ok'))
        self.assertEqual(self.post({'useful': True, 'comment': 'one too many'}).status_code, 503)
        self.assertEqual(len(self.stored()), feedback.MAX_COMMENTS_PER_DAY)
        feedback.init(None)
        self.assertEqual(self.post({'useful': True, 'comment': 'no redis'}).status_code, 503)

    def test_rate_limit(self):
        codes = [self.post({'useful': True, 'comment': 'again'}).status_code for _ in range(11)]
        self.assertEqual(codes, [200] * 10 + [429])

    def test_votes_are_client_funnel_events(self):
        for event in ('feedback_yes', 'feedback_no'):
            self.assertIn(event, funnel_metrics.CLIENT_EVENTS)
            self.client.post('/api/event', json={'event': event}, headers=ORIGIN)
        # A visitor cannot inflate the comment counter through /api/event.
        self.assertNotIn('feedback_comment', funnel_metrics.CLIENT_EVENTS)
        self.client.post('/api/event', json={'event': 'feedback_comment'}, headers=ORIGIN)
        day = funnel_metrics.get_day()
        self.assertEqual((day['feedback_yes'], day['feedback_no'], day['feedback_comment']), (1, 1, 0))

    def test_votes_are_never_tied_to_a_journey(self):
        journey = '12345678-1234-4234-8234-123456789abc'
        for event in ('feedback_yes', 'feedback_no'):
            self.client.post('/api/event', json={'event': event, 'journey_id': journey}, headers=ORIGIN)
        self.post({'useful': True, 'comment': 'Nice.', 'journey_id': journey})
        self.assertEqual([k for k in self.redis.hashes if 'journey' in k], [])
        self.assertNotIn('123456781234', json.dumps(self.redis.hashes))
        # Other events still keep their journey, so the funnel is unchanged.
        self.client.post('/api/event', json={'event': 'scan_started', 'journey_id': journey}, headers=ORIGIN)
        self.assertIn('resumeradar:journey:12345678123442348234123456789abc', self.redis.hashes)


class FeedbackAdminTests(FeedbackTestCase):
    def test_admin_read_needs_the_token(self):
        self.post({'useful': True, 'comment': 'Helpful.', 'may_quote': True})
        with patch.dict(os.environ, {'AUDIT_ADMIN_TOKEN': ''}):
            self.assertEqual(self.client.get('/api/admin/feedback').status_code, 503)
        with patch.dict(os.environ, {'AUDIT_ADMIN_TOKEN': 'test-token'}):
            self.assertEqual(self.client.get('/api/admin/feedback').status_code, 401)
            for token in ('nope', 'caf\u00e9'):
                wrong = self.client.get('/api/admin/feedback', headers={'Authorization': 'Bearer ' + token})
                self.assertEqual(wrong.status_code, 401)
            ok = self.client.get('/api/admin/feedback?days=abc', headers={'Authorization': 'Bearer test-token'})
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.headers['Cache-Control'], 'no-store')
            self.assertEqual([c['comment'] for c in ok.get_json()['comments']], ['Helpful.'])


class FeedbackPageTests(FeedbackTestCase):
    def test_privacy_page_describes_feedback(self):
        page = self.client.get('/privacy').data.decode()
        self.assertIn('Feedback on a report', page)
        self.assertIn('your comment, your Yes or No answer, whether you allow quoting and today', page)
        self.assertIn('delete it after 90 days', page)
        self.assertIn('Most web addresses, email addresses and phone numbers are removed before it is saved', page)

    def test_card_and_script_are_on_the_scan_page(self):
        home = self.client.get('/').data.decode()
        # The privacy sentence names every field backend/feedback.py stores.
        for needle in ('id="feedbackCard"', 'Was this report useful?', '/static/js/feedback.js',
                       'your comment, your Yes or No answer, whether you allow quoting and today',
                       'delete it after 90 days'):
            self.assertIn(needle, home)
        script = self.client.get('/static/js/feedback.js')
        self.addCleanup(script.close)
        self.assertEqual(script.status_code, 200)


if __name__ == '__main__':
    unittest.main()
