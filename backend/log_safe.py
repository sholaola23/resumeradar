"""Error text that is safe to write to the server logs.

An exception's message can quote the input that caused it, and on the scan
path that input is the user's CV or job description. The site promises that
"our server logs never include your CV text or the AI reply", so the scan,
email, PDF and AI handlers log only the error's type and, for API errors,
its HTTP status. Web addresses are logged only up to the "?".
"""
import logging
import re
import traceback

# "?" starts the query and "#" the fragment. Links pasted through other apps can
# arrive with either one encoded, once ("%3F", "%23") or more ("%253F").
_QUERY_START = re.compile(r'[?#]|%(?:25)*(?:3f|23)', re.IGNORECASE)


def address(url):
    """Return a web address up to its query, which can hold typed text."""
    return _QUERY_START.split(url, maxsplit=1)[0]


def where(exc_info):
    """Return a crash's traceback with error types but no messages.

    Like Python's own, it starts with the first error when one led to another.
    """
    error, parts = exc_info[1], []
    while error is not None and len(parts) < 10:
        parts.append(''.join(traceback.format_tb(error.__traceback__)) + describe(error))
        error = error.__cause__ or (None if error.__suppress_context__ else error.__context__)
    return '\nwhich led to:\n'.join(reversed(parts))


class LogFormatter(logging.Formatter):
    """Writes the app's own log lines, and libraries' lines without their message.

    A library that reads a CV or builds a report can quote it in a warning.
    What stays is the library, level, place in its code and error type.
    """

    def __init__(self, own_loggers):
        super().__init__('[%(asctime)s] %(levelname)s in %(module)s: %(message)s')
        self.own_loggers = own_loggers

    def format(self, record):
        if record.name in self.own_loggers:
            return super().format(record)
        # A library may log an error as the message, an argument or exc_info.
        values = [record.msg, *(record.args if isinstance(record.args, tuple) else ()),
                  record.exc_info[1] if record.exc_info else None]
        errors = [describe(value) for value in values if isinstance(value, BaseException)]
        return (f'[{self.formatTime(record)}] {record.levelname} in {record.name} '
                f'({record.module}.py line {record.lineno}): '
                f'{", ".join(dict.fromkeys(errors)) or "message left out"}')


def set_up_logging(*own_loggers):
    """Send every logger without a handler of its own, and Python warnings, through LogFormatter."""
    handler = logging.StreamHandler()
    handler.setFormatter(LogFormatter({'root', *own_loggers}))
    logging.getLogger().addHandler(handler)
    logging.captureWarnings(True)


def describe(error):
    """Return e.g. 'APIStatusError (status 429)' or 'KeyError'."""
    name = type(error).__name__
    status = getattr(error, 'status_code', None)
    if type(error).__module__.startswith('resend.'):
        # Resend keeps the status in `code`, sometimes as text.
        code = str(getattr(error, 'code', ''))
        status = int(code) if re.fullmatch(r'[1-5][0-9]{2}', code) else None
    return f"{name} (status {status})" if isinstance(status, int) else name
