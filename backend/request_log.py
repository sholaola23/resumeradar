"""gunicorn's logger, without the part of a web address after the "?".

That part can hold text somebody typed. gunicorn writes the address in the
request line and the Referer of its access log, and quotes it in its own
messages about refused and failed requests. gunicorn.conf.py puts this class in
gunicorn's place, so it applies whether the log is switched on by
GUNICORN_CMD_ARGS, the start command or a config file.
"""
import logging
import sys
import traceback

from gunicorn.glogging import Logger

from backend import log_safe

_REFUSED = 'Invalid request from ip='
_FAILED = ('Error handling request', 'Socket error processing request', 'Exception in post_request hook')


def _before_query(value):
    if isinstance(value, BaseException):
        return log_safe.describe(value)
    return value.partition('?')[0] if isinstance(value, str) else value


class _RequestMessages(logging.Filter):
    """Cleans gunicorn's messages about a request; start-up errors stay whole."""

    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(_before_query(arg) for arg in record.args)
        message = str(record.msg)
        if message.startswith(_REFUSED):
            # "Invalid request from ip=1.2.3.4: <quotes the request>". A refused
            # request can quote typed text with no "?" in front, so none is kept.
            # Whatever gunicorn refused it for is the exception being handled.
            error = sys.exc_info()[1]
            record.msg = f"{message.partition(': ')[0]}: {log_safe.describe(error)}"
        elif message.startswith(_FAILED) and record.exc_info:
            # Keep where it broke and the error type, not the error's own text.
            _, error, tb = record.exc_info
            record.exc_info = None
            record.exc_text = ''.join(traceback.format_tb(tb)) + log_safe.describe(error)
        return True


_request_messages = _RequestMessages()


class RequestLogger(Logger):
    def setup(self, cfg):
        super().setup(cfg)
        self.error_log.addFilter(_request_messages)

    def atoms(self, resp, req, environ, request_time):
        atoms = super().atoms(resp, req, environ, request_time)
        atoms = {name: _before_query(value) for name, value in atoms.items()}
        # "?" cuts the protocol off the request line too, so build it again.
        atoms['r'] = f"{atoms['m']} {_before_query(environ['RAW_URI'])} {atoms['H']}"
        atoms['q'] = atoms['{query_string}e'] = ''
        return atoms
