"""A request over the size limit is refused with a reason, never "Something
went wrong" (issues #163 and #137).

These cover routes added later as well as today's:
- every route that takes a body answers 413 to a request over its limit, 5 MB for
  an upload and 600 KB for anything else;
- every upload route (UPLOADS, which test_uploads_stay_in_memory.py keeps
  complete) also says so when only reading the body shows it is too large.
"""
import io
import json
import os
import re
import sys
import unittest
from unittest.mock import patch

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]

from docx import Document  # noqa: E402
from pypdf import PdfWriter  # noqa: E402
from werkzeug.test import EnvironBuilder, run_wsgi_app  # noqa: E402

from backend import upload_reader  # noqa: E402
from backend.resume_parser import PDF_UNREADABLE  # noqa: E402
from test_upload_limits import LINUX, NEEDS_TOO_MUCH, _pdf_with_form, _reader  # noqa: E402
from test_uploads_stay_in_memory import JD, UPLOADS, _form, product  # noqa: E402

LIMIT = 5 * 1024 * 1024
TOO_LARGE = {'error': 'Your CV is too large. Please choose a file under 5MB or paste your CV text.'}
TOO_MUCH_TEXT = {'error': 'That is too much text. Please paste just your CV (up to 50,000 characters) '
                          'and the job advert (up to 20,000 characters).'}
LETTER = '/api/generate/cover-letter'


def _send_like_gunicorn(path, body, content_type, with_length):
    """(status, JSON) for a POST as gunicorn passes it on. Flask's test client
    always adds a length and never marks where the body ends, so it can't
    stand in for a chunked request."""
    environ = EnvironBuilder(path=path, method='POST', data=body, content_type=content_type).get_environ()
    environ['wsgi.input_terminated'] = True
    if not with_length:
        del environ['CONTENT_LENGTH']
    chunks, status, _ = run_wsgi_app(product.app, environ, buffered=True)
    return int(status.split()[0]), json.loads(b''.join(chunks))


class TooLargeTests(unittest.TestCase):
    def setUp(self):
        product.limiter.enabled = False
        self.addCleanup(setattr, product.limiter, 'enabled', True)
        for patcher in (patch.dict(os.environ, {'CV_BUILDER_ENABLED': 'true'}),
                        patch.object(product.clinic, 'is_open', return_value=True),
                        patch.object(product, '_clinic_device', return_value='device')):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = product.app.test_client()

    def test_the_limit_is_still_5_mb(self):
        self.assertEqual(product.app.config['MAX_CONTENT_LENGTH'], LIMIT)

    def test_every_route_that_takes_a_body_says_a_request_is_too_large(self):
        text_limit = product.MAX_TEXT_BODY_LENGTH
        bodies = [('multipart/form-data; boundary=b', LIMIT, TOO_LARGE)]
        bodies += [(kind, size, TOO_MUCH_TEXT) for size in (text_limit, LIMIT)
                   for kind in ('application/json', 'application/x-www-form-urlencoded', 'text/plain', None)]
        checked = 0
        for rule in product.app.url_map.iter_rules():
            path = re.sub(r'<[^>]+>', 'x', rule.rule)
            for method in sorted(rule.methods & {'POST', 'PUT', 'PATCH', 'DELETE'}):
                for content_type, size, expected in bodies:
                    with self.subTest(path=path, method=method, content_type=content_type, size=size):
                        resp = self.client.open(path, method=method, data=b'x' * (size + 1), content_type=content_type)
                        self.assertEqual((resp.status_code, resp.get_json()), (413, expected))
                    checked += 1
        self.assertGreater(checked, 20)

    def test_the_closed_builder_stays_404_whatever_the_size(self):
        with patch.dict(os.environ, {'CV_BUILDER_ENABLED': 'false'}):
            resp = self.client.post('/api/build/generate-from-upload', data=b'x' * (LIMIT + 1))
        self.assertEqual(resp.status_code, 404)

    def test_a_file_of_exactly_5_mb_is_too_large_once_the_form_is_added(self):
        for view, path in UPLOADS.items():
            with self.subTest(view=view):
                resp = self.client.post(path, **_form('cv.pdf', b'x' * LIMIT))
                self.assertEqual((resp.status_code, resp.get_json()), (413, TOO_LARGE))

    def test_a_file_just_inside_the_limit_is_read(self):
        for view, path in UPLOADS.items():
            with self.subTest(view=view):
                resp = self.client.post(path, **_form('cv.pdf', b'x' * (LIMIT - 2000)))
                self.assertEqual(resp.status_code, 400)
                self.assertIn('PDF', resp.get_json()['error'])

    def test_uploads_sent_without_a_length_get_the_same_answer(self):
        for view, path in UPLOADS.items():
            form = _form('cv.pdf', b'x' * LIMIT)
            with self.subTest(view=view):
                self.assertEqual(_send_like_gunicorn(path, form['data'], form['content_type'], with_length=False),
                                 (413, TOO_LARGE))

    def test_an_upload_request_of_exactly_the_limit_is_called_a_large_file(self):
        padding = LIMIT - len(_form('cv.pdf', b'')['data'])
        for view, path in UPLOADS.items():
            form = _form('cv.pdf', b'x' * padding)
            self.assertEqual(len(form['data']), LIMIT)
            with self.subTest(view=view):
                self.assertEqual(_send_like_gunicorn(path, form['data'], form['content_type'], with_length=True),
                                 (413, TOO_LARGE))

    def test_far_too_much_pasted_text_is_not_called_a_large_file(self):
        for view, path in UPLOADS.items():
            with self.subTest(view=view):
                resp = self.client.post(path, data={'job_description': JD, 'resume_text': 'word ' * 200_000},
                                        content_type='multipart/form-data')
                self.assertEqual((resp.status_code, resp.get_json()), (413, TOO_MUCH_TEXT))


def _pdf(pages):
    writer, buf = PdfWriter(), io.BytesIO()
    for _ in range(pages):
        writer.add_blank_page(200, 200)
    writer.write(buf)
    return buf.getvalue()


def _docx(text):
    doc, buf = Document(), io.BytesIO()
    doc.add_paragraph(text)
    doc.save(buf)
    return buf.getvalue()


class ClinicRefusedFileTests(unittest.TestCase):
    """The clinic page drops a file the server marks bad_file, or it would keep
    sending it in place of the CV text the visitor then pastes."""

    def setUp(self):
        product.limiter.enabled = False
        self.addCleanup(setattr, product.limiter, 'enabled', True)
        for patcher in (patch.object(product.clinic, 'is_open', return_value=True),
                        patch.object(product, '_clinic_device', return_value='device')):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _post(self, status=400, **kwargs):
        resp = product.app.test_client().post('/api/clinic/scan', **kwargs)
        self.assertEqual(resp.status_code, status)
        return resp.get_json()

    def _assert_file_refused(self, error, status=400, name='cv.pdf', content=b'%PDF-'):
        self.assertEqual(self._post(status, **_form(name, content)), {'error': error, 'bad_file': True})

    def test_every_kind_of_refused_file_is_marked(self):
        kinds = {
            'wrong type': ('cv.txt', b'text'),
            'broken PDF': ('cv.pdf', b'x' * 1000),
            'broken DOCX': ('cv.docx', b'x' * 1000),
            'empty file': ('cv.pdf', b''),
            'scanned PDF, no text': ('cv.pdf', _pdf(1)),
            'too many pages': ('cv.pdf', _pdf(51)),
            'DOCX with no text': ('cv.docx', _docx('')),
            'too much text': ('cv.docx', _docx('Python developer. ' * 4000)),
        }
        for kind, (name, content) in kinds.items():
            with self.subTest(kind=kind):
                reply = self._post(**_form(name, content))
                self.assertTrue(reply['error'])
                self.assertIs(reply.get('bad_file'), True)

    # One test for each answer of the upload reader (backend/upload_reader.py).

    @LINUX
    def test_a_file_that_needs_too_much_memory_is_marked(self):
        with _reader(NEEDS_TOO_MUCH):
            self._assert_file_refused(upload_reader.TOO_HEAVY)

    def test_a_file_that_takes_too_long_is_marked(self):
        with _reader('while True: pass'), patch.object(upload_reader, 'READ_SECONDS', 1):
            self._assert_file_refused(upload_reader.TOO_HEAVY)

    def test_a_file_with_far_too_much_text_is_marked(self):
        self._assert_file_refused(upload_reader.TOO_MUCH_TEXT, name='cv.docx',
                                  content=_docx('word ' * (upload_reader.MAX_TEXT_CHARS // 4)))

    def test_a_pdf_with_an_unreadable_part_is_marked(self):
        self._assert_file_refused(PDF_UNREADABLE, content=_pdf_with_form(b'(Led a team) Tj /Bad Tz'))

    def test_a_file_sent_after_several_slow_ones_is_marked(self):
        product.limiter.enabled = True
        product.limiter.storage.reset()
        self.addCleanup(product.limiter.storage.reset)
        product._count_reading_time(product.clinic.reading_visitor('device'), product.READING_SECONDS_ALLOWED + 1)
        self._assert_file_refused(upload_reader.PAUSED, status=429)

    def test_a_file_that_only_has_to_wait_is_kept(self):
        # The page sends the same file again by itself.
        busy = {'error': product.CLINIC_BUSY_MESSAGE, 'busy': True}
        with patch.object(product, 'read_upload', return_value=upload_reader._refused(upload_reader.BUSY, status=503)):
            self.assertEqual(self._post(503, **_form('cv.pdf', b'%PDF-')), busy)
        with patch.object(product.clinic, 'ai_slots_full', return_value=True):
            self.assertEqual(self._post(503, **_form('cv.pdf', b'%PDF-')), busy)

    def test_every_answer_of_the_upload_reader_has_a_test_here(self):
        with open(upload_reader.__file__, encoding='utf-8') as fh:
            answers = set(re.findall(r'_refused\((\w+)[,)]', fh.read())) - {'message'}
        self.assertEqual(answers, {'TOO_HEAVY', 'TOO_MUCH_TEXT', 'PDF_UNREADABLE', 'PAUSED', 'BUSY'},
                         'Add a test above for each new answer, and a row to REFUSED in tests/user-check/flows.spec.ts.')

    def test_other_problems_do_not_blame_the_file(self):
        for data in ({'job_description': JD, 'resume_text': 'Hi'},
                     {'job_description': 'short', 'resume_file': (io.BytesIO(b'x'), 'cv.pdf')}):
            with self.subTest(data=data):
                self.assertFalse(self._post(data=data, content_type='multipart/form-data').get('bad_file'))


class CoverLetterRequestTests(unittest.TestCase):
    def setUp(self):
        product.limiter.enabled = False
        self.addCleanup(setattr, product.limiter, 'enabled', True)

    def test_a_broken_request_is_a_400_and_uses_nothing(self):
        text = {'resume_text': 'Python developer. ' * 10, 'job_description': JD}
        bad = [b'', b'{"resume_text":', b'[1]', b'"text"', b'null', b'5']
        bad += [json.dumps({**text, field: value}).encode()
                for field in ('resume_text', 'job_description', 'bundle_token') for value in (5, ['a'], {'a': 1}, True)]
        with patch.object(product, 'generate_cover_letter') as write, \
                patch.object(product.ai_ratelimit, 'check_and_increment') as use:
            for body in bad:
                with self.subTest(body=body[-60:]):
                    resp = product.app.test_client().post(LETTER, data=body, content_type='application/json')
                    self.assertEqual(resp.status_code, 400)
                    self.assertTrue(resp.get_json()['error'])
        write.assert_not_called()
        use.assert_not_called()


if __name__ == '__main__':
    unittest.main()
