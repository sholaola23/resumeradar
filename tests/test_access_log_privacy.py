"""Typed text and CV text may not reach the server's logs.

Text can get there in a web address (in the request line and the Referer), in
an error message, or in a library's own warnings. Each test runs gunicorn
with the Procfile's own command and with the log switched on the way Render
switches it on (its default GUNICORN_CMD_ARGS, see
https://render.com/docs/environment-variables), sends made-up text, and reads
everything the server wrote.
"""
import base64
import os
import re
import shlex
import socket
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RENDER_ARGS = '--preload --access-logfile - --bind=0.0.0.0:10000'
MARKER = 'JaneMarkerDoe'

# Stands in for an app whose error message quotes the address it was given.
CRASHING_APP = '''
def app(environ, start_response):
    query = environ['QUERY_STRING']
    if environ['PATH_INFO'] == '/late':
        start_response('200 OK', [('Content-Type', 'text/plain')])
        def body():
            yield b'x'
            raise ValueError(query)
        return body()
    if environ['PATH_INFO'] == '/chained':
        try:
            raise KeyError(query)
        except KeyError as e:
            raise ValueError('second') from e
    raise ValueError(query)
'''

# An app with a slow page, and one stuck in a search that stops the whole worker,
# as a scan with a long skill list once did.
SLOW_APP = '''
import re, time
def app(environ, start_response):
    if environ['PATH_INFO'] == '/slow':
        time.sleep(0.5)
    if environ['PATH_INFO'] == '/stuck':
        re.match('(a+)+$', 'a' * 60 + 'b')
    start_response('200 OK', [('Content-Type', 'text/plain')])
    return [b'ok']
'''

# The real app, plus one page that fails in the same way.
CRASHING_PAGE = '''
from flask import request
from app import app

@app.route('/crash/<path:rest>')
def crash(rest):
    try:
        raise KeyError(rest)
    except KeyError as e:
        raise ValueError(request.args.get('cv')) from e
'''

# The real app, plus a page where each library that handles a CV, a report or
# an email complains about the text it was given.
NOISY_PAGE = '''
import logging, warnings
from flask import request
from app import app

LIBRARIES = ('pypdf.generic', 'docx', 'lxml', 'fpdf.output', 'fontTools.subset', 'PIL.Image',
             'anthropic', 'httpx', 'resend', 'redis', 'flask-limiter', 'some_new_library')

@app.route('/noisy')
def noisy():
    text = request.args['cv']
    for name in LIBRARIES:
        logging.getLogger(name).warning('Odd text %s', text)
    try:
        raise ValueError(text)
    except ValueError as e:
        logging.getLogger('pypdf.reader').error(e)
        logging.getLogger('pypdf.xref').exception('Bad text ' + text)
    warnings.warn('Odd text ' + text)
    logging.warning('own line kept')
    app.logger.warning('app line kept')
    return 'ok'
'''


def _damaged_pdf(text):
    """A PDF that reads as a CV but has one broken text label holding `text`."""
    cv = 'Jo Example. Experience: Python developer, SQL reporting, Docker, five years at Example Ltd. ' * 3
    content = (f'BT /F1 9 Tf 20 700 Td ({cv}) Tj '
               f'/Span <</Lang (en) ({text})>> BDC (python) Tj EMC ET').encode()
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R '
        b'/Resources << /Font << /F1 5 0 R >> >> >>',
        b'<< /Length %d >>\nstream\n%s\nendstream' % (len(content), content),
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ]
    pdf, offsets = b'%PDF-1.4\n', []
    for number, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b'%d 0 obj\n%s\nendobj\n' % (number, body)
    xref = len(pdf)
    pdf += b'xref\n0 6\n0000000000 65535 f \n' + b''.join(b'%010d 00000 n \n' % o for o in offsets)
    return pdf + b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % xref


def _start_command():
    with open(os.path.join(REPO, 'Procfile'), encoding='utf-8') as fh:
        return re.search(r'^web:\s*(.+)$', fh.read(), re.M).group(1).strip()


def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Server:
    """gunicorn, started by the Procfile's command. `log` is set on exit."""

    def __init__(self, app='app:app', cmd_args=RENDER_ARGS, pythonpath='', options=()):
        self.port = _free_port()
        command = shlex.split(_start_command().replace('$PORT', str(self.port)))
        assert command[:2] == ['gunicorn', 'app:app'], command
        self.command = [sys.executable, '-m', 'gunicorn', app] + command[2:] + list(options)
        # No keys and no Redis, so the app calls nothing outside this machine.
        self.env = {'PATH': os.environ.get('PATH', ''), 'PYTHONPATH': pythonpath,
                    'PYTHON_DOTENV_DISABLED': '1', 'PYTHONUNBUFFERED': '1',
                    'GUNICORN_CMD_ARGS': cmd_args}

    def __enter__(self):
        self.out = tempfile.TemporaryFile()
        self.process = subprocess.Popen(self.command, cwd=REPO, env=self.env,
                                        stdout=self.out, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and self.process.poll() is None:
            try:
                socket.create_connection(('127.0.0.1', self.port), timeout=1).close()
                return self
            except OSError:
                time.sleep(0.1)
        self.__exit__()
        raise AssertionError('gunicorn did not start:\n' + self.log)

    def __exit__(self, *_exc):
        self.process.terminate()
        try:
            self.process.wait(timeout=60)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.out.seek(0)
        self.log = self.out.read().decode('utf-8', 'replace')
        self.out.close()

    def send(self, raw):
        """Send raw bytes, finish sending, and return the whole reply."""
        with socket.create_connection(('127.0.0.1', self.port), timeout=30) as s:
            s.sendall(raw if isinstance(raw, bytes) else raw.encode('latin-1'))
            s.shutdown(socket.SHUT_WR)
            reply = b''
            while True:
                try:
                    chunk = s.recv(65536)
                except ConnectionResetError:
                    break
                if not chunk:
                    break
                reply += chunk
        return reply.decode('latin-1')


def _request(target, *headers, method='GET'):
    return '\r\n'.join([f'{method} {target} HTTP/1.1', 'Host: localhost',
                        'Connection: close', *headers, '', ''])


class AccessLogPrivacyTest(unittest.TestCase):
    def test_render_yaml_starts_the_server_the_same_way(self):
        with open(os.path.join(REPO, 'render.yaml'), encoding='utf-8') as fh:
            self.assertIn(f'startCommand: {_start_command()}\n', fh.read())

    def test_the_log_keeps_the_request_but_not_the_query(self):
        with Server() as server:
            reply = server.send(_request(
                f'/privacy?job={MARKER}&x=1',
                f'Referer: https://example.com/jobs?cv={MARKER}',
                'User-Agent: log-test/1.0'))
            server.send(_request(f'/no-such-page?{MARKER}?{MARKER}'))
            server.send(_request(f'/api/scan?cv={MARKER}', 'Content-Length: 0', method='POST'))
            # Links pasted through other apps can arrive with the "?" encoded.
            server.send(_request(f'/twice%253Fcv={MARKER}', f'Referer: https://example.com/a%3fcv={MARKER}'))
            server.send(_request(f'/hash#cv={MARKER}', f'Referer: https://example.com/b#cv={MARKER}'))
        self.assertIn('200 OK', reply.splitlines()[0])
        self.assertNotIn(MARKER, server.log)
        # Address, time, method, path, status, size, referring page, browser, time taken.
        self.assertRegex(server.log, re.compile(
            r'^127\.0\.0\.1 - - \[\d\d/\w{3}/\d{4}:\d\d:\d\d:\d\d [+-]\d{4}\] '
            r'"GET /privacy HTTP/1\.1" 200 [1-9]\d* "https://example\.com/jobs" "log-test/1\.0" \d+ms -$', re.M))
        self.assertRegex(server.log, r'"GET /no-such-page HTTP/1\.1" 404 ')
        self.assertRegex(server.log, r'"POST /api/scan HTTP/1\.1" 400 ')
        self.assertRegex(server.log, r'"GET /twice HTTP/1\.1" 404 \d+ "https://example\.com/a"')
        self.assertRegex(server.log, r'"GET /hash HTTP/1\.1" 404 \d+ "https://example\.com/b"')

    def test_no_log_format_can_bring_the_query_back(self):
        fields = ['r', 'q', 'f', '{referer}i', '{raw_uri}e', '{query_string}e', '{http_referer}e']
        layout = 'FIELDS ' + ' '.join(f'%({name})s' for name in fields)
        args = f"{RENDER_ARGS} --access-logformat '{layout}'"
        with Server(cmd_args=args) as server:
            server.send(_request(f'/privacy?job={MARKER}', f'Referer: https://example.com/?cv={MARKER}'))
        self.assertIn('FIELDS GET /privacy HTTP/1.1', server.log)
        self.assertNotIn(MARKER, server.log)

    def test_refused_requests_are_logged_by_type_only(self):
        refused = {
            # An unencoded space makes the rest of the text look like the HTTP version.
            'InvalidHTTPVersion': f'GET /?cv=a {MARKER} HTTP/1.1\r\nHost: localhost\r\n\r\n',
            'InvalidRequestLine': f'{MARKER}\r\n\r\n',
            'InvalidRequestMethod': f'{MARKER}?{MARKER} / HTTP/1.1\r\nHost: localhost\r\n\r\n',
            'InvalidHeaderName': _request(f'/?cv={MARKER}', f'Bad {MARKER}: 1'),
            'InvalidHeader': _request(f'/?cv={MARKER}', f'Content-Length: {MARKER}'),
            'ObsoleteFolding': _request('/', 'X-One: 1', f' {MARKER}'),
        }
        # Debug level adds gunicorn's note about requests that stop half way.
        with Server(cmd_args=RENDER_ARGS + ' --log-level debug') as server:
            for raw in refused.values():
                self.assertRegex(server.send(raw), r'^HTTP/1\.1 400 ')
            server.send(f'GET /?cv={MARKER}')
            server.send(_request(f'/x%3Fcv={MARKER}'))
        self.assertNotIn(MARKER, server.log)
        for name in refused:
            self.assertIn(f'Invalid request from ip=127.0.0.1: {name}\n', server.log)
        self.assertIn('Ignored premature client disconnection. NoMoreData', server.log)

    def test_a_post_is_logged_when_it_starts_and_when_it_ends(self):
        with Server() as server:
            reply = server.send(_request(
                f'/api/scan?cv={MARKER}', f'Referer: https://example.com/?cv={MARKER}',
                'User-Agent: log-test/1.0', f'X-Note: {MARKER}',
                'Content-Type: application/x-www-form-urlencoded', f'Content-Length: {len(MARKER) + 12}',
                method='POST') + f'resume_text={MARKER}')
            server.send(_request(f'/x%253Fcv={MARKER}', 'Content-Length: 0', method='POST'))
        self.assertIn(' 400 ', reply.splitlines()[0])
        self.assertNotIn(MARKER, server.log)
        for path, status in (('/api/scan', 400), ('/x', 404)):
            # Nothing but the time, the address without its query, and the number.
            start = re.search(rf'^\[\d\d/\w{{3}}/\d{{4}}:\d\d:\d\d:\d\d [+-]\d{{4}}\] '
                              rf'"POST {path}" started (\d+-\d+)$', server.log, re.M)
            self.assertIsNotNone(start, server.log)
            end = re.search(rf'"POST {path} HTTP/1\.1" {status} .* \d+ms {start[1]}$', server.log, re.M)
            self.assertIsNotNone(end, server.log)
            self.assertLess(start.start(), end.start())

    def test_an_address_cannot_fake_a_log_line(self):
        with Server() as server:
            server.send(_request('/a\nfaked"line', 'Content-Length: 0', method='POST'))
            server.send(_request('/b\x85faked', 'Content-Length: 0', method='POST'))
        self.assertRegex(server.log, r'"POST /a%0Afaked%22line" started \d+-\d+\n')
        self.assertIn('"POST /a%0Afaked%22line HTTP/1.1" 404 ', server.log)
        self.assertEqual(server.log.count('"POST /b%85faked'), 2)
        self.assertNotIn('\nfaked', server.log)
        self.assertNotIn('\x85', server.log)

    def test_a_user_name_is_not_logged(self):
        sent = base64.b64encode(f'{MARKER}\n{MARKER}:x'.encode()).decode()
        with Server() as server:
            server.send(_request('/privacy', f'Authorization: Basic {sent}'))
        self.assertIn('127.0.0.1 - - [', server.log)
        self.assertNotIn(MARKER, server.log)

    def test_another_logger_does_not_break_requests(self):
        with Server(options=['--logger-class', 'gunicorn.glogging.Logger']) as server:
            reply = server.send(_request('/api/scan', 'Content-Length: 0', method='POST'))
        self.assertIn(' 400 ', reply.splitlines()[0])

    def test_the_log_shows_how_long_a_request_took(self):
        log = self.run_module(SLOW_APP, '/slow', '/quick')
        took = {path: int(ms) for path, ms in re.findall(r'"GET (/\w+) HTTP/1\.1" 200 .* (\d+)ms -$', log, re.M)}
        self.assertGreaterEqual(took['/slow'], 500)
        self.assertLess(took['/quick'], 500)

    def test_a_request_that_never_finishes_leaves_its_start_in_the_log(self):
        log = self.run_module(SLOW_APP, f'/stuck?cv={MARKER}', method='POST', options=['--timeout', '2'])
        worker = re.search(r'"POST /stuck" started (\d+)-\d+$', log, re.M)
        self.assertIsNotNone(worker, log)
        self.assertNotIn('"POST /stuck HTTP/1.1"', log)
        # gunicorn names the same worker when it stops it.
        self.assertIn(f'WORKER TIMEOUT (pid:{worker[1]})', log)

    def run_module(self, module, *targets, method='GET', options=()):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, 'crashing.py'), 'w', encoding='utf-8') as fh:
                fh.write(module)
            with Server(app='crashing:app', pythonpath=folder, options=options) as server:
                for target in targets:
                    server.send(_request(target, method=method))
        self.assertNotIn(MARKER, server.log)
        return server.log

    def test_a_crash_in_a_page_is_logged_without_the_error_message(self):
        log = self.run_module(CRASHING_PAGE, f'/crash/x%3F{MARKER}?cv={MARKER}')
        self.assertEqual(log.count('Exception on /crash/x'), 1)
        # The first error's type and place come before the one it led to.
        self.assertRegex(log, r'line \d+, in crash\n.*\nKeyError\nwhich led to:\n')
        self.assertRegex(log, r'Exception on /crash/x \[GET\]\n(.*\n)+.*crashing\.py", line \d+, in crash\n.*\nValueError\n')
        self.assertIn('"GET /crash/x HTTP/1.1" 500 ', log)

    def test_a_crash_outside_flask_is_logged_without_the_error_message(self):
        log = self.run_module(CRASHING_APP, *(f'{path}?cv={MARKER}' for path in ('/early', '/late', '/chained')))
        self.assertIn('Error handling request /early\n', log)
        # The error type and the place in the code are still there.
        self.assertEqual(len(re.findall(r'crashing\.py", line \d+.*\n.*\nValueError\n', log)), 3, log)
        self.assertRegex(log, r'\nKeyError\nwhich led to:\n')

    def test_library_messages_are_logged_without_their_text(self):
        log = self.run_module(NOISY_PAGE, f'/noisy?cv={MARKER}')
        for name in ('pypdf.generic', 'docx', 'fpdf.output', 'some_new_library'):
            self.assertRegex(log, rf'WARNING in {re.escape(name)} \(crashing\.py line \d+\): message left out\n')
        self.assertRegex(log, r'ERROR in pypdf\.reader \(.*\): ValueError\n')
        self.assertRegex(log, r'ERROR in pypdf\.xref \(.*\): ValueError\n')
        self.assertIn('WARNING in py.warnings ', log)
        self.assertEqual(log.count('own line kept'), 1)
        self.assertEqual(log.count('app line kept'), 1)

    def test_a_damaged_pdf_does_not_put_cv_text_in_the_log(self):
        job = 'We need a Python developer with SQL, Docker and reporting experience. ' * 3
        body = (f'--b\r\nContent-Disposition: form-data; name="job_description"\r\n\r\n{job}\r\n'
                f'--b\r\nContent-Disposition: form-data; name="resume_file"; filename="cv.pdf"\r\n'
                f'Content-Type: application/pdf\r\n\r\n').encode() + _damaged_pdf(MARKER) + b'\r\n--b--\r\n'
        with Server() as server:
            reply = server.send(_request('/api/scan', 'Content-Type: multipart/form-data; boundary=b',
                                         f'Content-Length: {len(body)}', method='POST').encode() + body)
        self.assertIn('200 OK', reply.splitlines()[0], reply[-300:])
        self.assertNotIn(MARKER, server.log)
        self.assertIn(' in pypdf.', server.log)  # the PDF did set off a warning

    def test_a_refused_event_logs_only_where_it_came_from(self):
        with Server() as server:
            server.send(_request('/api/event', f'Referer: https://other.example/x?job={MARKER}',
                                 'Content-Length: 0', method='POST'))
        self.assertNotIn(MARKER, server.log)
        self.assertIn('origin rejected: https://other.example/x\n', server.log)


if __name__ == '__main__':
    unittest.main()
