"""Error text that is safe to write to the server logs.

An exception's message can quote the input that caused it, and on the scan
path that input is the user's CV or job description. The site promises that
"our server logs never include your CV text or the AI reply", so the scan,
email, PDF and AI handlers log only the error's type and, for API errors,
its HTTP status. Web addresses are logged only up to the "?".
"""
import re
import traceback

# "?" starts the query and "#" the fragment. Links pasted through other apps can
# arrive with either one encoded, once ("%3F", "%23") or more ("%253F").
_QUERY_START = re.compile(r'[?#]|%(?:25)*(?:3f|23)', re.IGNORECASE)


def address(url):
    """Return a web address up to its query, which can hold typed text."""
    return _QUERY_START.split(url, maxsplit=1)[0]


def where(exc_info):
    """Return the traceback of a crash, ending in describe(error), not its message."""
    _, error, tb = exc_info
    return ''.join(traceback.format_tb(tb)) + describe(error)


def describe(error):
    """Return e.g. 'APIStatusError (status 429)' or 'KeyError'."""
    name = type(error).__name__
    status = getattr(error, 'status_code', None)
    return f"{name} (status {status})" if isinstance(status, int) else name
