"""
Upload Reader Module
Reads each uploaded CV in its own short-lived process, with a ceiling on the
memory and time it may use. If a file needs more, the visitor is asked for a
simpler version or to paste the text.

The file goes in through a pipe and the text comes back through one, so a CV
still never touches the disk.
"""

import fcntl
import json
import os
import resource
import signal
import subprocess
import sys
import threading
import time
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import BytesIO, StringIO

from backend import log_safe

# One upload is read at a time across the whole server, so these ceilings
# never add up. An ordinary CV takes well under a second.
# Memory is on top of what the libraries themselves need. A file is refused if
# reading it used more than READ_MEMORY_BYTES, a little under the hard ceiling,
# so nobody gets text that was cut short on the way there. The heaviest
# realistic CVs we made (2.5MB of graphics) fit. Raise these only after
# measuring the whole server: it has 512MB.
READ_MEMORY_BYTES = 48 * 1024 * 1024
HARD_MEMORY_BYTES = 66 * 1024 * 1024
# Processor time. The slowest realistic CVs took 0.25s as Word and 1.3s as PDF.
READ_CPU_SECONDS = {'docx': 1.5, 'pdf': 3.5}
READ_SECONDS = 12
WAIT_FOR_TURN_SECONDS = 8
# How many uploads in each worker may wait at once. That leaves 1 of a worker's
# threads free if it has 4 (Render's saved setting) and 3 if it has 6 (the
# Procfile), before any clinic AI calls.
_waiting = threading.BoundedSemaphore(3)
_OVER_THE_LIMIT = 75   # exit code of a reader that ran out of memory
# The routes refuse a CV over 50,000 characters, so there is no use in
# handing back many times that.
MAX_TEXT_CHARS = 100_000

TOO_HEAVY = ("That file is more complex than we can process. "
             "Please save a simpler version or paste your CV text.")
TOO_MUCH_TEXT = ("That file holds more text than a CV usually does. "
                 "Please upload just your CV or paste your CV text.")
BUSY = ("We're still reading other CVs. "
        "Please try again in a minute or paste your CV text.")
PAUSED = ("Your last few files took a long time to read. "
          "Please paste your CV text, or try another file in 5 minutes.")

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The reading process needs none of the app's keys, so it gets none.
_ENV_NAMES = ('PATH', 'PYTHONPATH', 'PYTHONHOME', 'LD_LIBRARY_PATH')


_COMMAND = [sys.executable, '-m', 'backend.upload_reader']


def _refused(message, **extra):
    return {"text": None, "error": message, "word_count": 0, **extra}


@contextmanager
def _turn(wait):
    """Yields True once it is this upload's turn, or False after `wait`
    seconds. The lock is shared by every worker, and the system drops it if
    the holder dies. This file is only opened to have something to lock."""
    with open(__file__, 'rb') as handle:
        deadline = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    yield False
                    return
                time.sleep(0.02)
        yield True


def read_upload(content, file_type, wait=WAIT_FOR_TURN_SECONDS, paused=lambda: False):
    """Text of an uploaded PDF or DOCX, given as bytes. Same result as
    resume_parser.parse_resume, plus a "status" for the reply if it wasn't
    read, and "seconds" of processor time if a process read it. `paused` says whether
    this visitor has to wait before sending another file."""
    if not _waiting.acquire(timeout=min(wait, 1)):
        return _refused(BUSY, status=503)
    try:
        return _read_in_turn(content, file_type, wait, paused)
    finally:
        _waiting.release()


def _read_in_turn(content, file_type, wait, paused):
    if paused():
        return _refused(PAUSED, status=429)
    with _turn(wait) as ours:
        if not ours:
            return _refused(BUSY, status=503)
        if paused():   # their earlier files may have been read meanwhile
            return _refused(PAUSED, status=429)
        before = _seconds_used_by_readers()
        result = _read_in_own_process(content, file_type)
        return {**result, "seconds": _seconds_used_by_readers() - before}


def _seconds_used_by_readers():
    """Processor time of this worker's finished reading processes. They run one
    at a time, so the difference across one of them is its own."""
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    return used.ru_utime + used.ru_stime


def _read_in_own_process(content, file_type):
    try:
        done = subprocess.run(
            [*_COMMAND, file_type],
            input=content, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=_ROOT, env={k: os.environ[k] for k in _ENV_NAMES if k in os.environ},
            timeout=READ_SECONDS)
    except subprocess.TimeoutExpired:
        print("Upload not read: out of time")
        return _refused(TOO_HEAVY)
    if done.returncode < 0 or done.returncode == _OVER_THE_LIMIT:   # below 0: stopped by the system
        print(f"Upload not read: reader ended with {done.returncode}")
        return _refused(TOO_HEAVY)
    if done.returncode:   # our fault, not the file's
        print(f"Upload reader failed: {done.stdout.decode()}")
        raise RuntimeError("upload reader failed")
    result = json.loads(done.stdout)
    log = result.pop("log")
    if log:
        print(log)
    return result


def _limit_this_process(file_type):
    """Sets the ceilings. Returns a check of whether the file was too heavy."""
    # If it crashes, the system must not save its memory, CV included, to disk.
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    # Counts only the time from here on, and ends the process when it runs out.
    signal.setitimer(signal.ITIMER_PROF, READ_CPU_SECONDS[file_type])
    if sys.platform != 'linux':   # macOS has no usable memory limit
        return lambda: False

    def memory(field):
        with open('/proc/self/status') as fh:
            return next(int(line.split()[1]) * 1024 for line in fh if line.startswith(field))

    before = memory('VmSize:')
    resource.setrlimit(resource.RLIMIT_AS, (before + HARD_MEMORY_BYTES,) * 2)
    return lambda: memory('VmPeak:') > before + READ_MEMORY_BYTES


def _watch_for_skipped_pdf_parts():
    """pypdf may catch an error, skip that part of the file and carry on, and a
    CV must never be scored with part of its text missing. Returns two lists
    that fill up if it did: parts that were too heavy, and other parts.

    NothingMissingTests lists every place in the libraries that catches any
    error, so an upgrade that adds one has to be checked."""
    from pypdf import PageObject, _page, errors, filters
    too_heavy, unreadable = [], []

    def noting(read, caught, note):
        def noted(*args, **kwargs):
            try:
                return read(*args, **kwargs)
            except caught:
                note.append(True)
                raise
        return noted

    # Only unpacking a part can ask for so much memory at once that it is
    # refused while the peak still looks low.
    filters.decode_stream_data = noting(filters.decode_stream_data, MemoryError, too_heavy)
    # A form is a part of the page that is kept separately.
    PageObject.extract_xform_text = noting(PageObject.extract_xform_text, Exception, unreadable)
    errors.LimitReachedError.__init__ = lambda *_args: unreadable.append(True)
    # pypdf ignores the forms after this many. The time allowed is the limit here.
    _page.MAX_XFORM_INVOCATIONS_PER_EXTRACTION = float('inf')
    return too_heavy, unreadable


def _main(file_type):
    from backend.resume_parser import PDF_UNREADABLE, load_library, parse_resume
    load_library(file_type)   # before the limits, which are for the file alone
    heavy_parts, unreadable_parts = _watch_for_skipped_pdf_parts() if file_type == 'pdf' else ([], [])
    too_heavy = _limit_this_process(file_type)
    content = BytesIO(sys.stdin.buffer.read())
    # Lines the parser logs go back with the result, for the server's own log.
    # A library's own messages are left out there, as they can quote the CV.
    log = StringIO()
    with redirect_stderr(log):   # where the log handler will write
        log_safe.set_up_logging()
    with redirect_stdout(log):
        result = parse_resume(file_path=content, file_type=file_type)
        if too_heavy() or heavy_parts:
            print("Upload not read: too much memory")
            result = _refused(TOO_HEAVY)
        elif result["text"] and unreadable_parts:
            print("Upload not read: part of the PDF was skipped")
            result = _refused(PDF_UNREADABLE)
        elif result["text"] and len(result["text"]) > MAX_TEXT_CHARS:
            result = _refused(TOO_MUCH_TEXT)
    sys.stdout.write(json.dumps({**result, "log": log.getvalue().strip()}))
    sys.stdout.flush()


def _run(file_type):
    try:
        _main(file_type)
    except MemoryError:
        os._exit(_OVER_THE_LIMIT)
    except Exception as exc:
        sys.stdout.write(log_safe.describe(exc))
        sys.stdout.flush()
        os._exit(1)


if __name__ == '__main__':
    _run(sys.argv[1])
