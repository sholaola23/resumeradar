"""Nothing after the "?" of a web address may reach the server's logs.

Text that ends up in an address would otherwise be kept in the request log:
once in the request line and again in the Referer. Each test runs gunicorn
with the Procfile's own command and with the log switched on the way Render
switches it on (its default GUNICORN_CMD_ARGS, see
https://render.com/docs/environment-variables), sends made-up text, and reads
everything the server wrote.
"""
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


def _start_command():
    with open(os.path.join(REPO, 'Procfile'), encoding='utf-8') as fh:
        return re.search(r'^web:\s*(.+)$', fh.read(), re.M).group(1).strip()


def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Server:
    """gunicorn, started by the Procfile's command. `log` is set on exit."""

    def __init__(self, app='app:app', cmd_args=RENDER_ARGS, pythonpath=''):
        self.port = _free_port()
        command = shlex.split(_start_command().replace('$PORT', str(self.port)))
        assert command[:2] == ['gunicorn', 'app:app'], command
        self.command = [sys.executable, '-m', 'gunicorn', app] + command[2:]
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
            s.sendall(raw.encode('latin-1'))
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
        # Address, time, method, path, status, size, referring page, browser.
        self.assertRegex(server.log, re.compile(
            r'^127\.0\.0\.1 - - \[\d\d/\w{3}/\d{4}:\d\d:\d\d:\d\d [+-]\d{4}\] '
            r'"GET /privacy HTTP/1\.1" 200 [1-9]\d* "https://example\.com/jobs" "log-test/1\.0"$', re.M))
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
        self.assertNotIn(MARKER, server.log)
        for name in refused:
            self.assertIn(f'Invalid request from ip=127.0.0.1: {name}\n', server.log)
        self.assertIn('Ignored premature client disconnection. NoMoreData', server.log)

    def crash_log(self, module, *targets):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, 'crashing.py'), 'w', encoding='utf-8') as fh:
                fh.write(module)
            with Server(app='crashing:app', pythonpath=folder) as server:
                for target in targets:
                    server.send(_request(target))
        self.assertNotIn(MARKER, server.log)
        return server.log

    def test_a_crash_in_a_page_is_logged_without_the_error_message(self):
        log = self.crash_log(CRASHING_PAGE, f'/crash/x%3F{MARKER}?cv={MARKER}')
        self.assertRegex(log, r'Exception on /crash/x \[GET\]\n(.*\n)+.*crashing\.py", line \d+, in crash\n.*\nValueError\n')
        self.assertIn('"GET /crash/x HTTP/1.1" 500 ', log)

    def test_a_crash_outside_flask_is_logged_without_the_error_message(self):
        log = self.crash_log(CRASHING_APP, *(f'{path}?cv={MARKER}' for path in ('/early', '/late', '/chained')))
        self.assertIn('Error handling request /early\n', log)
        # The error type and the place in the code are still there.
        self.assertEqual(len(re.findall(r'crashing\.py", line \d+.*\n.*\nValueError\n', log)), 3, log)


if __name__ == '__main__':
    unittest.main()
