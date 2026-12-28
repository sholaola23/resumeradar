"""Every uploaded document is read in a process of its own, one at a time, under
a ceiling on memory and time (backend/upload_reader.py).

The ceilings are tested with a stand-in for the parser, so they hold whatever
the document is and whichever library reads it. Routes added later are covered:
- no code in app.py may read a file except through read_upload;
- every view that reads request.files is run with a stand-in that needs too much;
- every route that takes a body, read from the app's own list, keeps bodies
  that aren't file uploads small.
"""
import ast
import io
import json
import os
import socket
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from docx import Document
from fpdf import FPDF
from pypdf import PdfReader, PdfWriter
from werkzeug.exceptions import RequestEntityTooLarge

from backend import resume_parser, upload_reader
from tests.test_uploads_stay_in_memory import REPO, UPLOADS, _form, product

LINUX = unittest.skipUnless(sys.platform == 'linux', 'macOS has no usable memory limit')
CV = 'Jane Sample\nBuilt Python services on AWS with Docker for five years.\nCafé 简历\n'


def _docx(text=CV):
    doc = Document()
    doc.add_paragraph(text)
    doc.add_table(1, 2).cell(0, 1).text = 'SQL'
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _pdf(password=None):
    pdf = FPDF()
    for _ in range(2):
        pdf.add_page()
        pdf.set_font('Helvetica', size=11)
        pdf.multi_cell(0, 6, 'Built Python services on AWS with Docker.')
    content = bytes(pdf.output())
    if password:
        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(content)))
        writer.encrypt(password, 'owner', algorithm='RC4-128')
        buf = io.BytesIO()
        writer.write(buf)
        content = buf.getvalue()
    return content


def _reader(body, setup=''):
    """The real reading process, except that `body` stands in for the parser."""
    code = ('import os, sys, time\nfrom backend import resume_parser, upload_reader\n'
            f'{setup}\ndef parse(**kwargs):\n'
            + ''.join(f'    {line}\n' for line in body.splitlines())
            + '    return {"text": "read", "error": None, "word_count": 1}\n'
              'resume_parser.parse_resume = parse\nupload_reader._run(sys.argv[1])\n')
    return patch.object(upload_reader, '_COMMAND', [sys.executable, '-c', code])


def _read(content=b'x', file_type='pdf'):
    """(result, what was logged)"""
    log = io.StringIO()
    with redirect_stdout(log):
        result = upload_reader.read_upload(content, file_type)
    return result, log.getvalue()


NEEDS_TOO_MUCH = 'held = [bytes(1024) for _ in range(400_000)]'   # about 400MB


class CeilingTests(unittest.TestCase):
    @LINUX
    def test_reading_that_needs_too_much_memory_is_refused(self):
        with _reader(NEEDS_TOO_MUCH):
            self.assertEqual(_read()[0]['error'], upload_reader.TOO_HEAVY)

    @LINUX
    def test_the_same_reading_is_allowed_without_the_ceiling(self):
        # Proves the test above is refused by the ceiling and nothing else.
        with _reader(NEEDS_TOO_MUCH, 'upload_reader._limit_this_process = lambda file_type: (lambda: False)'):
            self.assertEqual(_read()[0]['text'], 'read')

    @LINUX
    def test_text_from_a_parser_that_ran_short_and_carried_on_is_refused(self):
        with _reader('held = []\ntry:\n    while True: held.append(bytes(1024))\nexcept MemoryError: held = None'):
            result, log = _read()
        self.assertEqual(result['error'], upload_reader.TOO_HEAVY)
        self.assertIn('too much memory', log)

    def test_reading_that_never_ends_is_stopped(self):
        with _reader('time.sleep(60)'), patch.object(upload_reader, 'READ_SECONDS', 1):
            self.assertEqual(_read()[0]['error'], upload_reader.TOO_HEAVY)
        for file_type in product.ALLOWED_EXTENSIONS:
            # Processor time, so a file that keeps the server busy holds the
            # queue for far less than the time allowed to a slow machine.
            with self.subTest(file_type=file_type), _reader('while True: pass'):
                started = time.monotonic()
                self.assertEqual(_read(file_type=file_type)[0]['error'], upload_reader.TOO_HEAVY)
                self.assertLess(time.monotonic() - started, upload_reader.READ_SECONDS / 2)

    def test_the_next_upload_is_read_after_one_ends_its_process(self):
        with _reader('os.kill(os.getpid(), 9)'):
            self.assertEqual(_read()[0]['error'], upload_reader.TOO_HEAVY)
        self.assertIn('Built Python', _read(_docx(), 'docx')[0]['text'])

    def test_far_more_text_than_a_cv_is_not_handed_back(self):
        with _reader(f'return {{"text": "x" * {upload_reader.MAX_TEXT_CHARS + 1}, "error": None, "word_count": 1}}'):
            result = _read()[0]
        self.assertEqual((result['text'], result['error']), (None, upload_reader.TOO_MUCH_TEXT))

    def test_the_server_waits_less_than_the_page_does(self):
        # The page gives up on a scan after 60 seconds, and Claude needs most of that.
        self.assertLessEqual(upload_reader.WAIT_FOR_TURN_SECONDS + upload_reader.READ_SECONDS, 20)

    def test_a_broken_reader_is_not_blamed_on_the_file(self):
        log = io.StringIO()
        with _reader('import no_such_library'), redirect_stdout(log), self.assertRaises(RuntimeError):
            upload_reader.read_upload(b'x', 'pdf')
        self.assertIn('ModuleNotFoundError', log.getvalue())

    def test_a_crash_leaves_no_copy_of_the_cv(self):
        with _reader('import resource\nreturn {"text": str(resource.getrlimit(resource.RLIMIT_CORE)), '
                     '"error": None, "word_count": 1}'):
            self.assertEqual(_read()[0]['text'], '(0, 0)')


class OneAtATimeTests(unittest.TestCase):
    def test_uploads_are_read_one_at_a_time_across_processes(self):
        code = ('import sys; from backend import upload_reader as u; '
                'u._COMMAND = [sys.executable, "-c", sys.argv[1]]; print(u.read_upload(b"x", "pdf")["text"])')
        reader = ('import json, sys, time; a = time.monotonic(); time.sleep(.3); '
                  'print(json.dumps({"text": f"{a} {time.monotonic()}", "error": None, "word_count": 1, "log": ""}))')
        procs = [subprocess.Popen([sys.executable, '-c', code, reader], cwd=REPO, stdout=subprocess.PIPE, text=True)
                 for _ in range(4)]
        spans = sorted(tuple(map(float, p.communicate(timeout=60)[0].split())) for p in procs)
        self.assertEqual(len(spans), 4)
        for (_, ended), (started, _) in zip(spans, spans[1:]):
            self.assertLessEqual(ended, started)

    def test_an_upload_that_never_gets_its_turn_is_told_to_try_again(self):
        product.limiter.enabled = False
        self.addCleanup(setattr, product.limiter, 'enabled', True)
        with upload_reader._turn(0) as ours, \
                patch.object(product.clinic, 'is_open', return_value=True), \
                patch.object(product, '_clinic_device', return_value='device'):
            self.assertTrue(ours)
            client = product.app.test_client()
            scan = client.post('/api/scan', **_form('cv.docx', _docx()))
            clinic = client.post('/api/clinic/scan', **_form('cv.docx', _docx()))
            # Only so many may wait, so the rest of the site keeps a thread.
            for _ in range(3):
                self.assertTrue(upload_reader._waiting.acquire(blocking=False))
                self.addCleanup(upload_reader._waiting.release)
            started = time.monotonic()
            self.assertEqual(upload_reader.read_upload(b'x', 'pdf')['status'], 503)
            self.assertLess(time.monotonic() - started, 3)
        self.assertEqual((scan.status_code, scan.get_json()['error']), (503, upload_reader.BUSY))
        # The clinic page queues and retries by itself when it sees "busy".
        self.assertEqual((clinic.status_code, clinic.get_json()['busy']), (503, True))


class SameResultTests(unittest.TestCase):
    def test_same_result_as_the_parser_itself(self):
        for name, content, file_type in (
                ('docx', _docx(), 'docx'), ('pdf', _pdf(), 'pdf'), ('locked pdf', _pdf('secret'), 'pdf'),
                ('cut-off docx', _docx()[:9000], 'docx'), ('cut-off pdf', _pdf()[:600], 'pdf'),
                ('empty', b'', 'pdf'), ('wrong type', _pdf(), 'docx'), ('no text', _docx(''), 'docx')):
            with self.subTest(name):
                log = io.StringIO()
                with redirect_stdout(log):
                    expected = resume_parser.parse_resume(file_path=io.BytesIO(content), file_type=file_type)
                result, logged = _read(content, file_type)
                del result['seconds']   # taken off by _parse_upload
                self.assertEqual(result, expected)
                self.assertIn(log.getvalue().strip(), logged)

    def test_the_reading_process_is_given_no_keys(self):
        with patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'made-up'}), \
                _reader('return {"text": " ".join(os.environ), "error": None, "word_count": 1}'):
            names = _read()[0]['text'].split()
        self.assertIn('PATH', names)
        self.assertNotIn('ANTHROPIC_API_KEY', names)


class EveryRouteTests(unittest.TestCase):
    def setUp(self):
        product.limiter.enabled = False
        self.addCleanup(setattr, product.limiter, 'enabled', True)

    def test_app_reads_files_only_through_the_limits(self):
        with open(os.path.join(REPO, 'app.py'), encoding='utf-8') as fh:
            tree = ast.parse(fh.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and ast.unparse(node.func).endswith('parse_resume'):
                self.assertEqual([k.arg for k in node.keywords], ['pasted_text'],
                                 f'app.py:{node.lineno} Read files with read_upload, which limits memory and time.')
                self.assertEqual(node.args, [])

    def test_a_worker_does_not_hold_libraries_it_rarely_needs(self):
        # Each worker has its own copy, and that memory is needed for reading files.
        loaded = subprocess.run(
            [sys.executable, '-c', 'import sys; from unittest.mock import patch\n'
             'with patch("dotenv.load_dotenv"): import app\n'
             'print("LOADED", [m for m in ("pypdf", "stripe") if m in sys.modules])'],
            cwd=REPO, env={'PATH': os.environ['PATH']}, capture_output=True, text=True, timeout=60).stdout
        self.assertIn('LOADED []', loaded)

    @LINUX
    def test_every_upload_view_refuses_a_file_that_needs_too_much(self):
        for view, path in UPLOADS.items():
            with self.subTest(view=view), _reader(NEEDS_TOO_MUCH), \
                    patch.dict(os.environ, {'CV_BUILDER_ENABLED': 'true'}), \
                    patch.object(product.clinic, 'is_open', return_value=True), \
                    patch.object(product, '_clinic_device', return_value='device'):
                resp = product.app.test_client().post(path, **_form('cv.pdf', _pdf()))
                self.assertEqual((resp.status_code, resp.get_json()['error']), (400, upload_reader.TOO_HEAVY))

    def test_a_sender_of_slow_files_is_paused_and_nobody_else(self):
        product.limiter.enabled = True
        self.addCleanup(product.limiter.storage.reset)
        ordinary = 'return {"text": None, "error": "read", "word_count": 0}'
        # Slow, but inside every limit, so only its reading time gives it away.
        slow = 'while time.process_time() < 1: pass\nreturn {"text": None, "error": "slow", "word_count": 0}'
        stopped = 'while time.process_time() < 1: pass\nos.kill(os.getpid(), 9)'
        real_get = product.limiter.storage.get

        def no_reading_time(key):
            if key.startswith('reading-time:'):
                raise ConnectionError
            return real_get(key)

        for view, path in UPLOADS.items():
            sender = {}

            def send(reader):
                with _reader(reader), \
                        patch.dict(os.environ, {'CV_BUILDER_ENABLED': 'true'}), \
                        patch.object(product, 'READING_SECONDS_ALLOWED', 1.2), \
                        patch.object(product.clinic, 'is_open', return_value=True), \
                        patch.object(product, '_clinic_device', side_effect=lambda: sender['device']), \
                        patch.object(product, '_client_ip', side_effect=lambda: sender['address']):
                    resp = product.app.test_client().post(path, **_form('cv.pdf', b'%PDF-'))
                return resp.status_code, resp.get_json().get('error')

            for reader, error in ((slow, 'slow'), (stopped, upload_reader.TOO_HEAVY)):
                with self.subTest(view=view, error=error):
                    product.limiter.storage.reset()
                    sender.update(device='first', address='shared' if view == 'clinic_scan' else 'first')
                    for _ in range(5):   # ordinary files are free
                        self.assertEqual(send(ordinary), (400, 'read'))
                    sent = 0
                    while send(reader) == (400, error):
                        sent += 1
                        self.assertLess(sent, 4, 'A sender of slow files was never paused.')
                    self.assertGreater(sent, 0)
                    self.assertEqual(send(ordinary), (429, upload_reader.PAUSED))
                    # If the counts can't be read, nobody is locked out.
                    with patch.object(product.limiter.storage, 'get', side_effect=no_reading_time):
                        self.assertEqual(send(ordinary), (400, 'read'))
                    # A clinic goes by device, as the whole room shares an address.
                    sender['device'] = 'second'
                    if view != 'clinic_scan':
                        self.assertEqual(send(ordinary), (429, upload_reader.PAUSED))
                        sender['address'] = 'second'
                    self.assertEqual(send(ordinary), (400, 'read'))

    @LINUX
    def test_a_file_that_is_refused_at_once_is_not_counted_as_slow(self):
        with _reader('os.kill(os.getpid(), 9)'):
            result = _read()[0]
        self.assertEqual(result['error'], upload_reader.TOO_HEAVY)
        self.assertLess(result['seconds'], 1)

    def test_a_redis_that_stops_answering_does_not_hold_the_upload_queue(self):
        with socket.create_server(('127.0.0.1', 0)) as silent:   # accepts, never replies
            code = ('from unittest.mock import patch\nwith patch("dotenv.load_dotenv"): import app, time\n'
                    'started = time.monotonic()\ntry: app.limiter.storage.get("x")\n'
                    'except Exception: print("GAVE UP", time.monotonic() - started < 8)')
            out = subprocess.run([sys.executable, '-c', code], cwd=REPO, capture_output=True, text=True, timeout=60,
                                 env={'PATH': os.environ['PATH'],
                                      'REDIS_URL': f'redis://127.0.0.1:{silent.getsockname()[1]}/0'})
        self.assertIn('GAVE UP True', out.stdout, out.stderr)

    def test_the_first_part_of_each_file_is_free(self):
        product.limiter.enabled = True
        product.limiter.storage.reset()
        self.addCleanup(product.limiter.storage.reset)
        for seconds, counted in ((0.05, 0), (0.29, 0), (1.3, 1000)):
            product._count_reading_time('someone', seconds)
            self.assertEqual(product.limiter.storage.get('reading-time:someone'), counted)

    def test_a_busy_clinic_does_not_count_the_file_it_turned_away(self):
        # The page sends the same file again by itself, up to 20 times.
        product.limiter.enabled = True
        product.limiter.storage.reset()
        self.addCleanup(product.limiter.storage.reset)
        read = {'text': CV, 'error': None, 'word_count': 12, 'seconds': 2.0}

        def send():
            return product.app.test_client().post('/api/clinic/scan', **_form('cv.docx', _docx())).get_json()

        class NoSlot:
            ok = False
            __enter__ = lambda self: self
            __exit__ = lambda self, *exc: False

        with patch.object(product.clinic, 'is_open', return_value=True), \
                patch.object(product, '_clinic_device', return_value='device'), \
                patch.object(product.clinic, 'take', return_value='go'), \
                patch.object(product.clinic, 'give_back'), \
                patch.object(product, 'read_upload', return_value=read) as reader:
            with patch.object(product.clinic, 'ai_slots_full', return_value=True):
                self.assertTrue(send()['busy'])
            reader.assert_not_called()
            with patch.object(product.clinic, 'ai_slot', NoSlot):   # the last slot went while it was read
                for _ in range(5):
                    self.assertTrue(send()['busy'])
            self.assertEqual(reader.call_count, 5)
            self.assertEqual(product.limiter.storage.get('reading-time:clinic:device'), 0)

    def test_files_sent_together_are_checked_again_when_their_turn_comes(self):
        turns = iter([False, True])
        with _reader('return {"text": "read", "error": None, "word_count": 1}'):
            result = upload_reader.read_upload(b'x', 'pdf', paused=lambda: next(turns))
        self.assertEqual((result['status'], result['error']), (429, upload_reader.PAUSED))

    def test_bodies_that_are_not_uploads_are_kept_small_on_every_route(self):
        limit = product.MAX_TEXT_BODY_LENGTH
        checked = 0
        for rule in product.app.url_map.iter_rules():
            for method in sorted(rule.methods & {'POST', 'PUT', 'PATCH', 'DELETE'}):
                for content_type in ('application/json', 'application/x-www-form-urlencoded', 'text/plain', None):
                    with self.subTest(rule=rule.rule, content_type=content_type):
                        def body(size):
                            return product.app.test_request_context(
                                rule.rule, method=method, data=b'x' * size, content_type=content_type)
                        with body(limit):
                            self.assertEqual(len(product.request.get_data()), limit)
                        with body(limit + 1), self.assertRaises(RequestEntityTooLarge):
                            product.request.get_data()
                checked += 1
        self.assertGreater(checked, 10)

    def test_a_form_may_only_have_so_many_fields(self):
        for fields, allowed in ((900, True), (1100, False)):
            with self.subTest(fields=fields), product.app.test_request_context(
                    '/any', method='POST', data='&'.join(f'f{n}=x' for n in range(fields)),
                    content_type='application/x-www-form-urlencoded'):
                if allowed:
                    self.assertEqual(len(product.request.form), fields)
                else:
                    with self.assertRaises(RequestEntityTooLarge):
                        product.request.form

    def test_the_longest_real_text_fits(self):
        # The cover letter sends both texts; four bytes is the most a character takes.
        longest = json.dumps({'resume_text': '𝒜' * product.MAX_RESUME_CHARS,
                              'job_description': '𝒜' * product.MAX_JOB_DESCRIPTION_CHARS}, ensure_ascii=False)
        self.assertLess(len(longest.encode()), product.MAX_TEXT_BODY_LENGTH)

    def test_the_largest_report_request_fits(self):
        cv = ('Built Python services on AWS with Docker 𝒜𝒜𝒜𝒜𝒜𝒜𝒜𝒜𝒜𝒜𝒜𝒜𝒜𝒜𝒜𝒜𝒜𝒜𝒜𝒜. ' * 1000)[:product.MAX_RESUME_CHARS]
        skills = ('Python AWS Docker Kubernetes SQL Terraform Ansible Jenkins Java React Angular PostgreSQL MongoDB Redis '
                  'Kafka Spark Hadoop Tableau Excel Salesforce Azure Linux Git Agile Scrum Jira').split()
        # With no full stops the whole advert is one sentence, and the result
        # quotes it again for each missing skill.
        run_on = ('Required: ' + ' '.join(f'experience of {skill} in a busy team 𝒜𝒜𝒜𝒜,' for skill in skills * 20))
        short = 'Required: Python, AWS, Docker, Kubernetes, SQL and team leadership 𝒜𝒜𝒜𝒜. ' * 400
        client = product.app.test_client()
        for name, job in (('sentences', short), ('one long line', run_on)):
            scan = client.post('/api/scan', data={
                'resume_text': cv, 'job_description': job[:product.MAX_JOB_DESCRIPTION_CHARS]}).get_json()
            if name == 'one long line':   # so this does test a result too large to send whole
                self.assertGreater(len(json.dumps(scan, ensure_ascii=False).encode()), product.MAX_TEXT_BODY_LENGTH)
            report = {field: scan[field] for field in scan['report_fields']}   # reportPayload in scan-utils.js
            for path, data in (('/api/download-report', report),
                               ('/api/email-report', {'email': 'me@example.com', 'scan_data': report}),
                               ('/api/email-report/status', {'email': 'me@example.com', 'scan_data': report})):
                with self.subTest(job=name, path=path), \
                        patch.object(product, '_send_confirm_email', return_value=('sent', 200)), \
                        patch.object(product, '_is_confirmed', return_value=False), \
                        patch.dict(os.environ, {'RESEND_API_KEY': 'made-up'}):
                    body = json.dumps(data, ensure_ascii=False).encode()
                    self.assertLess(len(body), product.MAX_TEXT_BODY_LENGTH / 2)
                    self.assertEqual(client.post(path, data=body, content_type='application/json').status_code, 200)


if __name__ == '__main__':
    unittest.main()
