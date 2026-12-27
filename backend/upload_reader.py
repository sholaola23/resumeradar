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
READ_CPU_SECONDS = 6
READ_SECONDS = 12
WAIT_FOR_TURN_SECONDS = 8
# How many uploads in each worker may wait at once. The live site runs 4
# threads a worker, so the rest of the site always has one.
_waiting = threading.BoundedSemaphore(3)
_OVER_THE_LIMIT = 75   # exit code of a reader that ran out of memory
# The routes refuse a CV over 50,000 characters, so there is no use in
# handing back many times that.
MAX_TEXT_CHARS = 100_000

TOO_HEAVY = ("That file is more complex than we can process. "
             "Please save a simpler version or paste your CV text.")
TOO_MUCH_TEXT = ("That file holds more text than a CV usually does. "
                 "Please upload just your CV or paste your CV text.")
BUSY = ("We're reading a lot of CVs right now. "
        "Please try again in a minute or paste your CV text.")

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


def read_upload(content, file_type, wait=WAIT_FOR_TURN_SECONDS):
    """Text of an uploaded PDF or DOCX, given as bytes. Same result as
    resume_parser.parse_resume, plus "busy" if it never got its turn."""
    if not _waiting.acquire(timeout=min(wait, 1)):
        return _refused(BUSY, busy=True)
    try:
        return _read_in_turn(content, file_type, wait)
    finally:
        _waiting.release()


def _read_in_turn(content, file_type, wait):
    with _turn(wait) as ours:
        if not ours:
            return _refused(BUSY, busy=True)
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


def _limit_this_process():
    """Sets the ceilings. Returns a check of whether the file was too heavy."""
    # If it crashes, the system must not save its memory, CV included, to disk.
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (READ_CPU_SECONDS, READ_CPU_SECONDS))
    if sys.platform != 'linux':   # macOS has no usable memory limit
        return lambda: False

    def memory(field):
        with open('/proc/self/status') as fh:
            return next(int(line.split()[1]) * 1024 for line in fh if line.startswith(field))

    before = memory('VmSize:')
    resource.setrlimit(resource.RLIMIT_AS, (before + HARD_MEMORY_BYTES,) * 2)
    return lambda: memory('VmPeak:') > before + READ_MEMORY_BYTES


def _main(file_type):
    from backend.resume_parser import load_library, parse_resume
    load_library(file_type)   # before the limits, which are for the file alone
    too_heavy = _limit_this_process()
    content = BytesIO(sys.stdin.buffer.read())
    # Lines the parser logs go back with the result, for the server's own log.
    # A library's own messages are left out there, as they can quote the CV.
    log = StringIO()
    with redirect_stderr(log):   # where the log handler will write
        log_safe.set_up_logging()
    with redirect_stdout(log):
        result = parse_resume(file_path=content, file_type=file_type)
        if too_heavy():
            print("Upload not read: too much memory")
            result = _refused(TOO_HEAVY)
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
