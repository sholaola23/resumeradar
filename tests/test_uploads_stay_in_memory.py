"""No uploaded CV ever reaches the disk, so none can outlive its request, even
if the worker is killed while reading it (issue #25).

These cover upload routes added later as well as today's:
- every route that takes a request body keeps uploads in memory;
- app.py and backend/ hold no code that writes a file;
- a view that reads request.files must be listed in UPLOADS below, and each one
  is run with a real upload while every file opened for writing is recorded;
- each upload is read in a process of its own (backend/upload_reader.py), so the
  write-recording tests run the same parser here, where writes can be seen;
- pypdf and python-docx may not use temporary files anywhere we haven't checked;
- a real gunicorn worker is killed while it parses, and nothing is left behind.
"""
import ast
import glob
import importlib.util
import io
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid
import zipfile
from unittest.mock import patch

from docx import Document
from pypdf import PdfReader, PdfWriter, filters
from pypdf.generic import NameObject, StreamObject

with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    import app as product

from backend import resume_parser


def _read_here(content, file_type, **_options):
    """read_upload without the separate process, whose writes we couldn't see."""
    return resume_parser.parse_resume(file_path=io.BytesIO(content), file_type=file_type)


REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Random per run, so only a saved upload can hold it, never this file or its .pyc.
MARKER = f'made-up-cv-{uuid.uuid4().hex}'
JD = 'We need Python AWS Docker Kubernetes experience, required for this role. ' * 3

# View name -> path, for every view that reads request.files.
UPLOADS = {
    'scan_resume': '/api/scan',
    'build_generate_from_upload': '/api/build/generate-from-upload',
    'clinic_scan': '/api/clinic/scan',
}

_recording = threading.local()


def _record_writes(event, args):
    """Python reports every open() and os.open() here, temporary files too."""
    writes = getattr(_recording, 'writes', None)
    if writes is not None and event == 'open' and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
        writes.append(args[0])


sys.addaudithook(_record_writes)


class recorded_writes:
    def __enter__(self):
        _recording.writes = []
        return _recording.writes

    def __exit__(self, *_exc):
        _recording.writes = None


def _big_docx():
    """A valid made-up CV over the 500 KB at which Werkzeug spills to disk."""
    buf = io.BytesIO()
    doc = Document()
    doc.add_paragraph(f'{MARKER} Built Python services on AWS with Docker for five years.')
    doc.save(buf)
    with zipfile.ZipFile(buf, 'a') as zf:
        zf.writestr('padding.bin', os.urandom(900_000))
    return buf.getvalue()


def _jbig2_pdf():
    """A PDF whose page content claims the one format pypdf decodes on disk."""
    writer = PdfWriter()
    page = writer.add_blank_page(200, 200)
    content = StreamObject()
    content.set_data(MARKER.encode())
    content[NameObject('/Filter')] = NameObject('/JBIG2Decode')
    page[NameObject('/Contents')] = writer._add_object(content)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _jbig2_writes():
    """Run in a child process that has a jbig2dec program on its PATH. Returns
    the files written with the app as it is, then with pypdf allowed to use it."""
    def allowed():
        filters.JBIG2DEC_BINARY = filters.shutil.which('jbig2dec')
        return PdfReader

    results = []
    for load in (resume_parser._load_pypdf, allowed):
        with patch.object(product, 'read_upload', _read_here), \
                patch.object(resume_parser, '_load_pypdf', load), recorded_writes() as writes:
            resp = product.app.test_client().post('/api/scan', **_form('cv.pdf', _jbig2_pdf()))
        results.append({'error': resp.get_json()['error'],
                        'writes': [str(w) for w in writes if 'jbig2' in str(w)]})
    return results


def _form(filename, content):
    """A posted form with a job description and a file, as bytes. Built here
    because Flask's test client writes a large upload to a temporary file."""
    return {
        'content_type': 'multipart/form-data; boundary=b',
        'data': (f'--b\r\nContent-Disposition: form-data; name="job_description"\r\n\r\n{JD}\r\n'
                 f'--b\r\nContent-Disposition: form-data; name="resume_file"; filename="{filename}"\r\n\r\n'
                 ).encode() + content + b'\r\n--b--\r\n',
    }


def _views_reading_files(source):
    """Names of the functions in source that touch request.files."""
    return {
        func.name for func in ast.walk(ast.parse(source))
        if isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef))
        and any(isinstance(n, ast.Attribute) and n.attr == 'files' for n in ast.walk(func))
    }


# Modules and calls that exist to put something on disk.
_WRITER_MODULES = {'tempfile', 'shutil'}
_WRITER_CALLS = {'write_text', 'write_bytes', 'makedirs', 'mkdir', 'mkstemp', 'mkdtemp', 'touch'}


def _file_writes(source):
    """(line, reason) for each place in source that could write a file."""
    tree = ast.parse(source)
    in_memory = {
        target.id for node in ast.walk(tree) if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Call) and ast.unparse(node.value.func) in ('io.BytesIO', 'BytesIO')
        for target in node.targets if isinstance(target, ast.Name)
    }
    found = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = {a.name.split('.')[0] for a in node.names} | {(getattr(node, 'module', '') or '').split('.')[0]}
            if names & _WRITER_MODULES:
                found.append((node.lineno, 'imports a module that writes files'))
        if not isinstance(node, ast.Call):
            continue
        name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, 'id', '')
        if name == 'open':
            if ast.unparse(node.func) == 'os.open':
                found.append((node.lineno, 'os.open'))
            modes = [a for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)
                     and re.fullmatch(r'[rwaxbt+U]{1,4}', a.value)]
            modes += [k.value for k in node.keywords if k.arg == 'mode']
            # A mode held in a variable can't be checked, so it counts as a write.
            unknown = len(node.args) > 1 and not modes
            if unknown or any(not isinstance(m, ast.Constant) or set(m.value) & set('wax+') for m in modes):
                found.append((node.lineno, 'opens a file for writing'))
        elif name == 'save':
            if not (node.args and isinstance(node.args[0], ast.Name) and node.args[0].id in in_memory):
                found.append((node.lineno, '.save() to something other than a BytesIO'))
        elif name == 'output' and (node.args or node.keywords):
            found.append((node.lineno, '.output() to a file'))
        elif name in _WRITER_CALLS:
            found.append((node.lineno, name))
    return found


class ParserLibraryTests(unittest.TestCase):
    def test_a_pdf_that_pypdf_would_decode_on_disk_is_not_written(self):
        with tempfile.TemporaryDirectory(prefix='rr-jbig2-') as folder:
            program = os.path.join(folder, 'jbig2dec')
            with open(program, 'w') as fh:
                fh.write('#!/bin/sh\nexit 1\n')
            os.chmod(program, 0o755)
            run = subprocess.run(
                [sys.executable, '-c', 'import json, tests.test_uploads_stay_in_memory as t; '
                                       'print("RESULT" + json.dumps(t._jbig2_writes()))'],
                cwd=REPO, env={'PATH': os.pathsep.join([folder, os.environ['PATH']]), 'TMPDIR': folder},
                capture_output=True, text=True, timeout=60)
        self.assertIn('RESULT', run.stdout, run.stderr)
        ours, allowed = json.loads(run.stdout.split('RESULT')[1])
        # The second run proves this PDF does reach pypdf's on-disk decoder.
        self.assertTrue(allowed['writes'])
        self.assertEqual(ours['writes'], [])
        self.assertIn('Could not read that PDF', ours['error'])

    def test_the_parsers_use_no_temporary_files_we_have_not_checked(self):
        found = []
        for package in ('pypdf', 'docx'):
            root = os.path.dirname(importlib.util.find_spec(package).origin)
            for path in glob.glob(os.path.join(root, '**', '*.py'), recursive=True):
                with open(path, encoding='utf-8') as fh:
                    uses = re.findall(r'\b(?:mkstemp|mkdtemp|\w*Temporary(?:File|Directory))\(', fh.read())
                found += [f'{package}/{os.path.relpath(path, root)} {use}' for use in uses]
        # The one known use is the JBIG2 decoder, which backend/resume_parser.py turns off.
        self.assertEqual(found, ['pypdf/filters.py TemporaryDirectory('],
                         'A parser upgrade uses a temporary file in a new place. Check a CV cannot reach it.')


class EveryRouteTests(unittest.TestCase):
    def test_every_route_that_takes_a_body_keeps_uploads_in_memory(self):
        big = b'%PDF-' + MARKER.encode() + b'x' * 900_000
        checked = 0
        for rule in product.app.url_map.iter_rules():
            for method in sorted(rule.methods & {'POST', 'PUT', 'PATCH', 'DELETE'}):
                path = re.sub(r'<[^>]+>', 'x', rule.rule)
                with self.subTest(path=path, method=method), \
                        product.app.test_request_context(
                            path, method=method, data={'any_name': (io.BytesIO(big), 'cv.pdf')}), \
                        recorded_writes() as writes:
                    upload = product.request.files['any_name']
                    self.assertIsInstance(upload.stream, io.BytesIO)
                    self.assertEqual(len(upload.read()), len(big))
                    self.assertEqual(writes, [])
                checked += 1
        self.assertGreater(checked, 10)


class NoFileWritesInCodeTests(unittest.TestCase):
    def test_app_and_backend_never_write_a_file(self):
        found = []
        for path in [os.path.join(REPO, 'app.py'), *glob.glob(os.path.join(REPO, 'backend', '**', '*.py'), recursive=True)]:
            with open(path, encoding='utf-8') as fh:
                found += [f'{os.path.relpath(path, REPO)}:{line} {why}' for line, why in _file_writes(fh.read())]
        self.assertEqual(found, [], 'The app writes nothing to disk, so a CV cannot be left there. '
                                    'Keep files in memory (io.BytesIO).')

    def test_the_check_catches_each_way_of_writing(self):
        for bad in ('resume_file.save(path)', 'request.files["cv"].save(os.path.join(d, n))',
                    'open(path, "wb")', 'open(path, mode="a")', 'open(path, mode)', 'os.open(path, flags)',
                    'Path(p).open("w")', 'Path(p).write_bytes(data)', 'import tempfile',
                    'from tempfile import NamedTemporaryFile', 'import shutil', 'pdf.output("cv.pdf")',
                    'os.makedirs(folder)'):
            self.assertTrue(_file_writes(bad), bad)
        for fine in ('open(path)', 'open(path, "rb")', 'zf.open(info)', 'pdf.output()',
                     'buf = io.BytesIO()\ndoc.save(buf)'):
            self.assertEqual(_file_writes(fine), [], fine)


class UploadRouteTests(unittest.TestCase):
    def setUp(self):
        product.limiter.enabled = False
        self.addCleanup(setattr, product.limiter, 'enabled', True)
        # Whether each upload was already closed when _parse_upload handed back.
        # Flask closes it anyway at the end of the request, which is too late.
        self.dropped = []
        real_parse_upload = product._parse_upload

        def parse_upload(resume_file, *args, **options):
            try:
                return real_parse_upload(resume_file, *args, **options)
            finally:
                self.dropped.append(resume_file.stream.closed)

        patcher = patch.object(product, '_parse_upload', parse_upload)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_every_upload_view_is_listed_here(self):
        with open(os.path.join(REPO, 'app.py'), encoding='utf-8') as fh:
            views = _views_reading_files(fh.read())
        self.assertEqual(views, set(UPLOADS), 'Add each view that reads request.files to UPLOADS in this file.')

    def test_real_uploads_are_read_without_touching_the_disk(self):
        for view, path in UPLOADS.items():
            seen = {}

            def read(*args, **_options):
                seen['text'] = _read_here(*args)['text']
                # Stop here: what the route does with the text is tested elsewhere.
                return {'text': None, 'error': 'stop', 'word_count': 0}

            with self.subTest(view=view), \
                    patch.dict(os.environ, {'CV_BUILDER_ENABLED': 'true'}), \
                    patch.object(product, 'read_upload', read), \
                    patch.object(product.clinic, 'is_open', return_value=True), \
                    patch.object(product, '_clinic_device', return_value='device'):
                form = _form('cv.docx', _big_docx())
                with recorded_writes() as writes:
                    resp = product.app.test_client().post(path, **form)
                self.assertEqual(resp.get_json().get('error'), 'stop')
                self.assertIn(MARKER, seen['text'])
                self.assertEqual(writes, [])
                # Dropped once read, not held while the AI call runs.
                self.assertEqual(self.dropped, [True])
                self.dropped.clear()

    def test_the_upload_is_dropped_when_the_parser_fails(self):
        with patch.object(product, 'read_upload', side_effect=RuntimeError('parser failed')):
            resp = product.app.test_client().post('/api/scan', **_form('cv.docx', _big_docx()))
        self.assertEqual(resp.status_code, 500)
        self.assertEqual(self.dropped, [True])


# Runs the real app under gunicorn, but holds it where the upload is read until killed.
_STUCK_APP = '''
import os, time
from unittest.mock import patch
with patch('dotenv.load_dotenv'):
    import app as product
def stuck(*args, **kwargs):
    with open(os.environ['PARSING_FLAG'] + '.new', 'w') as fh:
        fh.write(str(os.getpid()))
    os.rename(os.environ['PARSING_FLAG'] + '.new', os.environ['PARSING_FLAG'])
    time.sleep(120)
product.read_upload = stuck
app = product.app
'''


class KilledWorkerTests(unittest.TestCase):
    def _files_with_marker(self, folders, since):
        found = []
        for folder in folders:
            for where, dirs, files in os.walk(folder):
                dirs[:] = [d for d in dirs if d not in ('.git', '.venv', 'venv', 'node_modules')]
                for name in files:
                    path = os.path.join(where, name)
                    if os.path.getmtime(path) < since:
                        continue
                    with open(path, 'rb') as fh:
                        if MARKER.encode() in fh.read():
                            found.append(path)
        return found

    def _kill_while_parsing(self, sig):
        with tempfile.TemporaryDirectory(prefix='rr-kill-') as work:
            tmp = os.path.join(work, 'tmp')
            os.mkdir(tmp)
            flag = os.path.join(work, 'parsing')
            with open(os.path.join(work, 'stuck_app.py'), 'w') as fh:
                fh.write(_STUCK_APP)
            with socket.socket() as s:
                s.bind(('127.0.0.1', 0))
                port = s.getsockname()[1]
            started = time.time() - 1
            server = subprocess.Popen(
                [sys.executable, '-m', 'gunicorn', 'stuck_app:app', '--chdir', REPO,
                 '--bind', f'127.0.0.1:{port}', '--threads', '2'],
                env={'PATH': os.environ['PATH'], 'TMPDIR': tmp, 'PARSING_FLAG': flag,
                     'PYTHONPATH': os.pathsep.join([work, REPO]), 'PYTHONDONTWRITEBYTECODE': '1'},
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                sender = threading.Thread(target=self._upload, args=(port,), daemon=True)
                sender.start()
                deadline = time.time() + 60
                while not os.path.exists(flag):
                    self.assertLess(time.time(), deadline, 'the upload never reached the parser')
                    time.sleep(.05)
                with open(flag) as fh:
                    os.kill(int(fh.read()), sig)
                # The connection drops when the worker is gone. gunicorn follows
                # its own timeout signal (SIGABRT) with SIGKILL.
                sender.join(3)
                server.kill()
                server.wait()
                with open(flag) as fh:
                    try:
                        os.kill(int(fh.read()), signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                return self._files_with_marker([REPO, tmp], started)
            finally:
                server.kill()
                server.wait()

    @staticmethod
    def _upload(port):
        form = _form('cv.pdf', f'%PDF-{MARKER}'.encode() + b'x' * 900_000)
        request = urllib.request.Request(f'http://127.0.0.1:{port}/api/scan', form['data'],
                                         {'Content-Type': form['content_type']})
        for _ in range(300):
            try:
                urllib.request.urlopen(request, timeout=60)
                return
            except urllib.error.URLError as exc:
                if not isinstance(exc.reason, ConnectionRefusedError):
                    return
                time.sleep(.2)
            except OSError:
                return

    def test_a_hard_kill_leaves_no_cv(self):
        self.assertEqual(self._kill_while_parsing(signal.SIGKILL), [])

    def test_a_worker_timeout_leaves_no_cv(self):
        self.assertEqual(self._kill_while_parsing(signal.SIGABRT), [])


if __name__ == '__main__':
    unittest.main()
