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
import pathlib
import socket
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import docx
import pypdf
from docx import Document
from fpdf import FPDF
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NullObject, NumberObject,
)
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


def _pdf_with_form(form_text=b'(Led a team of five) Tj', before=b'', empty_image=False, levels=1, draw=b'/X1 Do'):
    """A page that says "Built Python services", then draws a form. The form is
    the last thing on the page, so nothing after it can notice a problem.
    `before` is drawn first, and can use /X2, a form with no text.
    `levels` is how many forms the text is inside, one within the next."""
    name = NameObject
    font = DictionaryObject({name('/Type'): name('/Font'), name('/Subtype'): name('/Type1'),
                             name('/BaseFont'): name('/Helvetica')})
    fonts = DictionaryObject({name('/Font'): DictionaryObject({name('/F1'): font})})
    writer = PdfWriter()
    page = writer.add_blank_page(600, 800)
    form = DecodedStreamObject()
    form.set_data(b'BT /F1 12 Tf 10 700 Td ' + form_text + b' ET')
    form.update({name('/Type'): name('/XObject'), name('/Subtype'): name('/Form'), name('/Resources'): fonts,
                 name('/BBox'): ArrayObject(map(NumberObject, (0, 0, 600, 800)))})
    for _ in range(levels - 1):
        outer = DecodedStreamObject()
        outer.set_data(b'/X1 Do')
        outer.update({**form, name('/Resources'): DictionaryObject({
            **fonts, name('/XObject'): DictionaryObject({name('/X1'): writer._add_object(form)})})})
        form = outer
    blank = DecodedStreamObject()
    blank.set_data(b'0 0 9 9 re f')
    blank.update({name('/Type'): name('/XObject'), name('/Subtype'): name('/Form'), name('/Resources'): fonts})
    content = DecodedStreamObject()
    content.set_data(b'BT /F1 12 Tf 10 750 Td (Built Python services) Tj ET ' + before + b' ' + draw)
    page[name('/Contents')] = writer._add_object(content)
    page[name('/Resources')] = DictionaryObject({
        **fonts, name('/XObject'): DictionaryObject({
            name('/X1'): NullObject() if empty_image else writer._add_object(form),
            name('/X2'): writer._add_object(blank)})})
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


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


class NothingMissingTests(unittest.TestCase):
    """A CV is refused rather than scored with part of its text missing because
    the reader reached a limit or couldn't read a form."""

    # Every place in the installed libraries that catches any error, so might
    # skip text and carry on. If an upgrade changes this list, check whether
    # _watch_for_skipped_pdf_parts still notices, then update it.
    CATCHES_ANY_ERROR = {
        # Forms, limits and unpacking: noticed by _watch_for_skipped_pdf_parts.
        'pypdf/_page.py _extract_text',
        'pypdf/_reader.py _read_xref', 'pypdf/_reader.py _read_xref_other_error',
        'pypdf/_reader.py _read_xref_tables_and_trailers', 'pypdf/_reader.py _rebuild_xref_table',
        'pypdf/_reader.py root_object', 'pypdf/generic/_data_structures.py read_from_stream',
        # One number, name, character or position at a time, with a fallback.
        'pypdf/_cmap.py _parse_encoding', 'pypdf/_codecs/__init__.py fill_from_encoding',
        'pypdf/_reader.py _read_standard_xref_table', 'pypdf/_reader.py get_object',
        'pypdf/_text_extraction/__init__.py crlf_space_check', 'pypdf/_text_extraction/__init__.py get_text_operands',
        'pypdf/_text_extraction/_text_extractor.py _handle_cm',
        'pypdf/_text_extraction/_text_extractor.py _handle_restore_graphics_state',
        'pypdf/_text_extraction/_text_extractor.py _handle_tf', 'pypdf/generic/_base.py __new__',
        'pypdf/generic/_base.py read_from_stream', 'pypdf/generic/_utils.py create_string_object',
        # Not used to read text: links, passwords, images, copying and editing.
        'pypdf/_doc_common.py get_pages_showing_field', 'pypdf/_doc_common.py open_destination',
        'pypdf/_encryption.py _encode_password', 'pypdf/_page.py __delitem__', 'pypdf/_page.py _debug_for_extract',
        'pypdf/generic/_base.py _reference_clone', 'pypdf/generic/_data_structures.py __init__',
        'pypdf/generic/_data_structures.py _clone', 'pypdf/generic/_data_structures.py clone',
        'pypdf/generic/_data_structures.py insert_child', 'pypdf/generic/_data_structures.py replicate',
        'pypdf/generic/_image_xobject.py _xobj_to_image',
    }

    def test_no_new_place_in_the_libraries_can_skip_text_unnoticed(self):
        found = set()

        def look(node, where, function):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.ExceptHandler):
                    names = {n.id for n in ast.walk(child.type) if isinstance(n, ast.Name)} if child.type else set()
                    if not names or names & {'Exception', 'BaseException', 'MemoryError'}:
                        found.add(f'{where} {function}')
                look(child, where, getattr(child, 'name', None) or function)

        for library in (docx, pypdf):
            folder = pathlib.Path(library.__file__).parent
            for path in folder.rglob('*.py'):
                if path.name != '_writer.py':   # the app never writes a PDF with pypdf
                    look(ast.parse(path.read_text(encoding='utf-8')), path.relative_to(folder.parent).as_posix(), '')
        self.assertEqual(found, self.CATCHES_ANY_ERROR)

    def test_a_part_that_needs_too_much_memory_refuses_the_whole_pdf(self):
        for caught in ('Exception', 'MemoryError'):
            with self.subTest(caught=caught), _reader(
                    f'try: filters.decode_stream_data(None)\nexcept {caught}: pass',
                    'from pypdf import filters\ndef short(stream): raise MemoryError\n'
                    'filters.decode_stream_data = short'):
                self.assertEqual(_read()[0]['error'], upload_reader.TOO_HEAVY)


    def test_a_pdf_with_a_readable_form_is_read_in_full(self):
        text = _read(_pdf_with_form())[0]['text']
        self.assertIn('Built Python services', text)
        self.assertIn('Led a team of five', text)

    def test_a_pdf_with_an_unreadable_form_is_refused(self):
        result, log = _read(_pdf_with_form(b'(Led a team) Tj /Bad Tz'))
        self.assertEqual((result['text'], result['error']), (None, resume_parser.PDF_UNREADABLE))
        self.assertNotIn('Led a team', log)

    def test_an_image_that_is_missing_does_not_refuse_the_pdf(self):
        self.assertIn('Built Python services', _read(_pdf_with_form(empty_image=True))[0]['text'])

    def test_a_form_drawn_after_thousands_of_others_is_read(self):
        self.assertIn('Led a team of five', _read(_pdf_with_form(before=b'/X2 Do ' * 5001))[0]['text'])

    def test_limits_reached_inside_a_form_refuse_the_whole_pdf(self):
        too_long = b'(%s) Tj ' % (b'word ' * 2000) * (resume_parser.MAX_PDF_TEXT_CHARS // 8000 + 1)
        self.assertEqual(_read(_pdf_with_form(too_long))[0]['error'], resume_parser._PDF_TOO_MUCH)
        with patch.object(resume_parser, 'PDF_EXTRACT_SECONDS', -1):
            text, error = resume_parser.extract_text_from_pdf(io.BytesIO(_pdf_with_form()))
        self.assertEqual((text, error), (None, resume_parser._PDF_TOO_COMPLEX))

    def test_a_cv_is_not_refused_for_how_its_text_is_stored(self):
        # Just under the longest CV the routes accept.
        cv = b'(Led Python work for a busy team in SQL.) Tj 0 -10 Td ' * (product.MAX_RESUME_CHARS // 42)
        wide = b'(Led%sPython) Tj 0 -10 Td ' % (b' ' * 300) * 400
        for what, content in {
                **{f'{levels} levels': _pdf_with_form(cv, levels=levels) for levels in (1, 2, 3, 4, 8)},
                'wide gaps': _pdf_with_form(wide)}.items():
            with self.subTest(what=what):
                result = _read(content)[0]
                self.assertIsNone(result['error'])
                self.assertGreater(result['word_count'], 700)
                self.assertLessEqual(len(result['text']), product.MAX_RESUME_CHARS)

    def test_every_character_of_a_pdf_counts_once(self):
        long_line = b'(%s) Tj ' % (b'word ' * 200)
        for what, content in {
                'on the page': _pdf_with_form(before=long_line, draw=b''),
                'in a form': _pdf_with_form(long_line),
                'three levels down': _pdf_with_form(long_line, levels=3),
                'drawn twice': _pdf_with_form(long_line, levels=2, draw=b'/X1 Do /X1 Do'),
                'on the page and in a form': _pdf_with_form(long_line, before=b'BT /F1 9 Tf (Then more) Tj ET'),
                'two pages': _pdf()}.items():
            with self.subTest(what=what):
                text = resume_parser.extract_text_from_pdf(io.BytesIO(content))[0]
                size = len(''.join(text.split()))
                for limit, error in ((size, None), (size - 1, resume_parser._PDF_TOO_MUCH)):
                    with patch.object(resume_parser, 'MAX_PDF_TEXT_CHARS', limit):
                        self.assertEqual(resume_parser.extract_text_from_pdf(io.BytesIO(content))[1], error)

    def test_a_merged_word_cell_is_read_once(self):
        doc = Document()
        table = doc.add_table(3, 4)
        for column, text in enumerate(('Python', 'SQL', 'Python', 'Docker')):
            table.cell(2, column).text = text
        table.cell(0, 0).merge(table.cell(1, 3)).text = 'Led a team of five'
        buf = io.BytesIO()
        doc.save(buf)
        self.assertEqual(_read(buf.getvalue(), 'docx')[0]['text'],
                         'Led a team of five\nPython | SQL | Python | Docker')

    def test_a_limit_pypdf_reaches_and_carries_on_from_is_noticed(self):
        with _reader('from pypdf.errors import LimitReachedError\n'
                     'try: raise LimitReachedError("full")\nexcept Exception: pass'):
            self.assertEqual(_read()[0]['error'], resume_parser.PDF_UNREADABLE)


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

    @LINUX
    def test_every_upload_view_refuses_a_file_with_almost_no_text(self):
        # The minimum pasted text has. Without it a CV made of pictures scored 0%.
        for view, path in UPLOADS.items():
            for name, content in (('cv.docx', _docx('Jo Bloggs ' * 9)), ('cv.pdf', _pdf())):
                with self.subTest(view=view, name=name), \
                        patch.dict(os.environ, {'CV_BUILDER_ENABLED': 'true'}), \
                        patch.object(product, 'extract_keywords_from_text') as scored, \
                        patch.object(product.clinic, 'is_open', return_value=True), \
                        patch.object(product, '_clinic_device', return_value='device'):
                    resp = product.app.test_client().post(path, **_form(name, content))
                    self.assertEqual((resp.status_code, resp.get_json()['error']), (400, product.FILE_TOO_SHORT_MESSAGE))
                    scored.assert_not_called()

    def test_a_cv_without_spaces_is_long_enough_uploaded_or_pasted(self):
        cvs = {
            'Chinese': '张伟，数据分析师。五年使用Python和SQL分析销售数据的经验，负责搭建报表并向管理层汇报。' * 6,
            'Japanese': '佐藤花子。データアナリストとして五年間、PythonとSQLで売上データを分析し、報告書を作成しました。' * 5,
            'Chinese after a link': 'https://example.com/in/wang，' + '数据分析师，五年使用分析销售数据的经验，负责搭建报表。' * 12,
            'spaces lost': 'BuiltPythonservicesonAWSandledateamoffiveengineers.' * 6,
        }
        for name, cv in cvs.items():
            self.assertLess(len(cv.split()), 20)
            for how in ('uploaded', 'pasted'):
                form = _form('cv.docx', _docx(cv)) if how == 'uploaded' else {
                    'data': {'job_description': 'We need a data analyst with Python and SQL for our sales team. ' * 3, 'resume_text': cv}}
                with self.subTest(cv=name, how=how), patch.object(product, 'get_ai_suggestions', return_value={}):
                    resp = product.app.test_client().post('/api/scan', **form)
                    self.assertEqual(resp.status_code, 200, resp.get_json().get('error'))
        self.assertIn('too short', resume_parser.parse_resume(pasted_text='张伟 数据分析师')['error'])
        # A link in place of the CV is one word, however long.
        self.assertIn('too short', resume_parser.parse_resume(pasted_text='https://example.com/' + 'a' * 300)['error'])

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
        read = {'text': CV * 2, 'error': None, 'word_count': 24, 'seconds': 2.0}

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
            self.assertEqual(product.limiter.storage.get(f'reading-time:{product.clinic.reading_visitor("device")}'), 0)

    def test_a_clinic_device_is_only_stored_as_a_hash(self):
        product.limiter.enabled = True
        product.limiter.storage.reset()
        self.addCleanup(product.limiter.storage.reset)
        read = {'text': None, 'error': 'x', 'word_count': 0, 'seconds': 2.0}
        with patch.object(product.clinic, 'is_open', return_value=True), \
                patch.object(product, '_clinic_device', return_value='raw-device-id'), \
                patch.object(product, 'read_upload', return_value=read):
            product.app.test_client().post('/api/clinic/scan', **_form('cv.docx', _docx()))
        keys = list(product.limiter.storage.storage)
        self.assertTrue([key for key in keys if key.startswith('reading-time:clinic:')], keys)
        self.assertNotIn('raw-device-id', ' '.join(keys))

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

    def test_far_too_long_an_advert_is_not_called_a_fault(self):
        sent = {'resume_text': CV, 'job_description': 'word ' * 140_000}
        with patch.object(product.clinic, 'is_open', return_value=True), \
                patch.object(product, '_clinic_device', return_value='device'):
            for path in ('/api/generate/cover-letter', '/api/clinic/rewrite'):
                with self.subTest(path=path):
                    reply = product.app.test_client().post(path, json=sent)
                    self.assertEqual((reply.status_code, reply.get_json()), (413, {'error': product.TOO_MUCH_TEXT_MESSAGE}))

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
