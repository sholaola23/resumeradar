"""gunicorn's logger, without the part of a web address after the "?".

That part can hold text somebody typed. gunicorn writes the address in the
request line and the Referer of its access log, and quotes it in its own
messages about refused and failed requests. gunicorn.conf.py puts this class in
gunicorn's place, however the log is switched on. Starting gunicorn with
another config file (-c) or --logger-class would bypass it.
"""
import logging
import sys

from gunicorn.glogging import Logger

from backend import log_safe

_REFUSED = 'Invalid request from ip='
_FAILED = ('Error handling request', 'Socket error processing request', 'Exception in post_request hook')


class _RequestMessages(logging.Filter):
    """Cleans gunicorn's messages about a request; start-up errors stay whole."""

    def filter(self, record):
        message = str(record.msg)
        # At debug level gunicorn also notes each request's path.
        about_request = message.startswith(_FAILED) or record.levelno == logging.DEBUG
        if isinstance(record.args, tuple):
            record.args = tuple(
                log_safe.describe(arg) if isinstance(arg, BaseException)
                else log_safe.address(arg) if about_request and isinstance(arg, str) else arg
                for arg in record.args)
        if message.startswith(_REFUSED):
            # "Invalid request from ip=1.2.3.4: <quotes the request>". A refused
            # request can quote typed text with no "?" in front, so none is kept.
            # Whatever gunicorn refused it for is the exception being handled.
            error = sys.exc_info()[1]
            record.msg = f"{message.partition(': ')[0]}: {log_safe.describe(error)}"
        elif message.startswith(_FAILED) and record.exc_info:
            record.exc_text = log_safe.where(record.exc_info)
            record.exc_info = None
        return True


_request_messages = _RequestMessages()


class RequestLogger(Logger):
    def setup(self, cfg):
        super().setup(cfg)
        self.error_log.addFilter(_request_messages)

    def atoms(self, resp, req, environ, request_time):
        atoms = super().atoms(resp, req, environ, request_time)
        atoms = {name: log_safe.address(value) if isinstance(value, str) else value
                 for name, value in atoms.items()}
        # The cut takes the protocol off the request line too, so build it again.
        atoms['r'] = f"{atoms['m']} {log_safe.address(environ['RAW_URI'])} {atoms['H']}"
        atoms['q'] = atoms['{query_string}e'] = ''
        return atoms
