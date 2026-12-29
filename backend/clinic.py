"""
Clinic mode: a private, time-boxed copy of the CV check for a live workshop.

It opens at /clinic only while an access code is set and the current time is
inside the window, and returns the normal 404 otherwise. Everything is set on
Render, never in the repo:

    CLINIC_ACCESS_CODE   the code people type (6+ characters)
    CLINIC_OPENS         start, ISO 8601 with offset, e.g. 2031-05-10T00:00+00:00
    CLINIC_CLOSES        end (exclusive), same format
    CLINIC_TIPS          optional tips, one per line; a line starting with "+"
                         is confirmed, any other line shows as a placeholder

Clinic mode keeps less than the public site: no AI cache, no stored text, and
only counters in Redis (a hash of a random device id, daily counts). Limits are
counted per device (a signed cookie), not per IP address, because a whole room
on one Wi-Fi shares an IP. AI spend comes from its own pool in ai_budget.
"""

import hashlib
import hmac
import os
import re
import secrets
import threading
from datetime import datetime, timezone

from backend.keyword_engine import CERTIFICATIONS, TECHNICAL_SKILLS

COOKIE_NAME = "rr_clinic"

# Per device, per UTC day.
DAILY_LIMITS = {"scan": 10, "rewrite": 3}
# Per code, per UTC day: a backstop if the code is shared widely.
CODE_DAILY_SCAN_LIMIT = 500
# Canva-ready versions across every device on the code in one day. A new
# device cookie resets the per-device count, so this caps what one person
# clearing cookies can spend (200 x about $0.025 = $5).
CODE_DAILY_REWRITE_LIMIT = 200

# Clinic AI calls in flight at once, per gunicorn worker (3 workers with 6
# threads each on Render, so 12 of the 18 request slots), so a room of
# people always leaves 2 threads per worker for the public site. A request
# that finds no slot free gets a 503 "busy" at once and the page retries 4
# to 9 seconds later; waiting here would hold a request thread doing
# nothing. A load test of a 60-person room (4 scans and 2 Canva versions
# each) served every request with these settings and the public home page
# never took over 0.1 s; with 4 threads and 3 slots it stalled for up to 18 s.
AI_SLOTS_PER_WORKER = 4
AI_SLOT_WAIT_SECONDS = 0

_MIN_CODE_LENGTH = 6
_COUNT_PREFIX = "resumeradar:clinic:"
_DAY_TTL = 86400

_redis = None
_slots = threading.BoundedSemaphore(AI_SLOTS_PER_WORKER)
_process_key = None


def init(redis_client):
    global _redis
    _redis = redis_client


# ---------------------------------------------------------------------------
# Window and code
# ---------------------------------------------------------------------------
def _parse_time(value):
    """An ISO 8601 time; one with no offset is taken as UTC. None if unreadable."""
    try:
        when = datetime.fromisoformat((value or "").strip())
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def _code():
    code = (os.getenv("CLINIC_ACCESS_CODE") or "").strip()
    return code if len(code) >= _MIN_CODE_LENGTH else ""


def closes_at():
    return _parse_time(os.getenv("CLINIC_CLOSES"))


def is_open(now=None):
    """True only with a code set and now inside [CLINIC_OPENS, CLINIC_CLOSES).
    Anything missing or unreadable means closed."""
    if not _code():
        return False
    opens, closes = _parse_time(os.getenv("CLINIC_OPENS")), closes_at()
    if opens is None or closes is None:
        return False
    now = now or datetime.now(timezone.utc)
    return opens <= now < closes


def _normalise_code(value):
    return re.sub(r"\s+", "", str(value or "")).upper()


def code_matches(attempt):
    code = _code()
    if not code:
        return False
    return hmac.compare_digest(_normalise_code(attempt).encode("utf-8"),
                               _normalise_code(code).encode("utf-8"))


# ---------------------------------------------------------------------------
# Device cookie
# ---------------------------------------------------------------------------
def _key():
    global _process_key
    secret = os.getenv("FLASK_SECRET_KEY") or os.getenv("AUDIT_HMAC_SECRET")
    if not secret:
        # Local runs only; production sets FLASK_SECRET_KEY (see report_signing).
        if _process_key is None:
            _process_key = secrets.token_bytes(32)
        return _process_key
    return hmac.new(secret.encode("utf-8"), b"resumeradar-clinic-device-v1", hashlib.sha256).digest()


def _sign(device_id, expires, code):
    # The code is part of the signature, so changing CLINIC_ACCESS_CODE
    # signs every existing device out.
    msg = f"{device_id}.{expires}.{_normalise_code(code)}".encode("utf-8")
    return hmac.new(_key(), msg, hashlib.sha256).hexdigest()


def new_device_token(now=None):
    """A fresh signed token for a device that entered the right code, and its
    expiry (the window's close). None if the clinic is closed."""
    closes = closes_at()
    if not is_open(now) or closes is None:
        return None, None
    device_id = secrets.token_hex(16)
    expires = int(closes.timestamp())
    return f"v1.{device_id}.{expires}.{_sign(device_id, expires, _code())}", expires


_TOKEN_RE = re.compile(r"v1\.([0-9a-f]{32})\.([0-9]{1,12})\.([0-9a-f]{64})", re.ASCII)


def device_from_token(token, now=None):
    """The device id from a valid, unexpired token while the clinic is open,
    else None."""
    if not is_open(now):
        return None
    match = _TOKEN_RE.fullmatch(token or "")
    if not match:
        return None
    device_id, expires, sig = match.group(1), int(match.group(2)), match.group(3)
    now_ts = (now or datetime.now(timezone.utc)).timestamp()
    if expires <= now_ts:
        return None
    if not hmac.compare_digest(sig, _sign(device_id, expires, _code())):
        return None
    return device_id


# ---------------------------------------------------------------------------
# Daily counts
# ---------------------------------------------------------------------------
def _redis_expected():
    return bool(os.getenv("REDIS_URL") or os.getenv("RENDER"))


def _day():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _device_hash(device_id):
    return hmac.new(_key(), device_id.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def reading_visitor(device_id):
    """Who a device's reading time is counted against (_parse_upload in app.py)."""
    return f"clinic:{_device_hash(device_id)}"


class Use:
    """One counted go, so it can be given back when nothing was spent."""

    def __init__(self, keys):
        self.keys = keys


# Count a go against the device and (for scans) the code, refusing if either
# is spent. Returns 1 if counted.
_TAKE_SCRIPT = """
for i = 1, #KEYS do
  if tonumber(redis.call('GET', KEYS[i]) or '0') + 1 > tonumber(ARGV[i]) then
    return 0
  end
end
for i = 1, #KEYS do
  redis.call('INCR', KEYS[i])
  redis.call('EXPIRE', KEYS[i], ARGV[#KEYS + 1])
end
return 1
"""


def take(kind, device_id):
    """Count one go of kind ("scan" or "rewrite") for this device today.
    Returns a Use, or None when a limit is reached or the count can't be
    checked where Redis is expected (fails closed)."""
    day = _day()
    keys = [f"{_COUNT_PREFIX}{kind}:{day}:{_device_hash(device_id)}"]
    limits = [DAILY_LIMITS[kind]]
    if kind == "scan":
        keys.append(f"{_COUNT_PREFIX}code_scans:{day}")
        limits.append(CODE_DAILY_SCAN_LIMIT)
    else:
        keys.append(f"{_COUNT_PREFIX}code_rewrites:{day}")
        limits.append(CODE_DAILY_REWRITE_LIMIT)
    if not _redis:
        return None if _redis_expected() else Use([])
    try:
        ok = _redis.eval(_TAKE_SCRIPT, len(keys), *keys, *[str(n) for n in limits], str(_DAY_TTL))
        return Use(keys) if int(ok) == 1 else None
    except Exception:
        return None


def give_back(use):
    """Return a go that cost nothing: busy, or the budget refused before
    any AI call was sent."""
    if use is None or not use.keys or not _redis:
        return
    try:
        for key in use.keys:
            if int(_redis.decr(key)) < 0:
                _redis.set(key, 0, keepttl=True)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# AI slots
# ---------------------------------------------------------------------------
def ai_slots_full():
    """True if a scan started now would find no slot."""
    if not _slots.acquire(blocking=False):
        return True
    _slots.release()
    return False


class ai_slot:
    """Context manager: hold one of this worker's clinic AI slots. .ok is
    False if none came free within AI_SLOT_WAIT_SECONDS."""

    def __init__(self, wait=None):
        self.wait = AI_SLOT_WAIT_SECONDS if wait is None else wait
        self.ok = False

    def __enter__(self):
        self.ok = _slots.acquire(timeout=self.wait)
        return self

    def __exit__(self, *exc):
        if self.ok:
            _slots.release()
        return False


# ---------------------------------------------------------------------------
# Identifier removal
# ---------------------------------------------------------------------------
REMOVED = "[removed]"

# "*+", "++" and "?+" keep all they matched: Python doesn't try shorter matches.
_EMAIL_RE = re.compile(r"(?<![A-Za-z0-9._%+'\-])[A-Za-z0-9._%+'\-]++@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
# 12-digit national ID numbers (NNNNNN-NN-NNNN, with or without separators).
_ID_CARD_RE = re.compile(r"(?<![\d+])\d{6}[- ]?\d{2}[- ]?\d{4}(?!\d)")
# Passport-style numbers: one or two letters, then 6 to 9 digits and an
# optional check letter ("S1234567D"). Capitals
# may have a space or dash before the digits ("P 12345678"); lower case
# only joined ("a12345678"), so ordinary words before a number are kept.
_PASSPORT_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:[A-Z]{1,2}[- ]?|[a-z]{1,2})\d{6,9}[A-Za-z]?(?![A-Za-z0-9])")
# An ID number in any layout, for use only where a label says it is one: digits
# in groups ("1234 5678", "12.345.678") or letters among them ("C01X00T47").
# It stops before a range of years.
_ID_NUMBER = (
    r"(?:[A-Za-z]{0,2}[- ]?\d(?:(?:[ \-–]{0,3}(?!(?:19|20)\d\d ?[\-–] ?(?:19|20)\d\d)|[./])\d){4,19}(?:[A-Za-z]|[ \-][A-Z](?![+#]))?"
    r"|(?![A-Za-z]{3})(?=(?:[A-Za-z]{0,9}\d){5})[A-Za-z0-9]{6,24}(?:[\-./]\d{1,9}){0,4})(?![A-Za-z0-9%])")
# One spread over table cells ("1 | 2 | 3"), for straight after a label only: a
# row of skills and ratings looks much the same.
_SPREAD_ID_NUMBER = (
    r"(?:[A-Za-z]{1,2}[ \t]*+\|[ \t]*+)?+\d{1,4}(?:[ \t]*+\|[ \t]*+\d{1,4}(?![A-Za-z0-9.%])){1,24}+"
    r"(?:[ \t]*+\|[ \t]*+[A-Za-z](?![A-Za-z0-9+#]))?+")
# The label, such as "Passport No:", "NRIC" or "I.C. number (if any)".
# "Digital identity" isn't one.
_ID_NAME = (r"(?:passport|nric|mykad|kad\s++pengenalan|i/c(?=\s*+(?:no|num|card|[:|]))|nino?|national\s++insurance|ni(?=\s*+(?:no|num)|[\s:|]*+[a-z]{2} ?\d\d ?\d\d ?\d\d ?[a-d]\b)"
            r"|identification(?=\s*+:)|(?:identity|identification)(?=[\s|]*+(?:card|document|no|num|\#)))")
_NEW_WORD = r"(?![a-z]{3}|[a-z]{1,2}+(?!\d| \d\d \d\d))"   # or a number straight after: "IDA1234567"
_ID_LABEL = (
    r"(?i:\b(?:" + _ID_NAME + r"|i\.?[cd](?:(?=card|no|num)|" + _NEW_WORD + r")\.?)(?:\s*+(?:card|document|details))?+"
    r"(?:[ \t]*+\([^()|\n]{1,40}\))?+"
    r"(?:[\s|]*+(?:(?:no|number|num)" + _NEW_WORD + r"\.?|\#))?+(?:[ \t]*+\([^()|\n]{1,40}\))?+)")
# The number after its label, on the same line, the next line or in the next
# table cell. The label is kept and the number removed.
_LABELLED_ID_RE = re.compile(
    "(" + _ID_LABEL + r"(?:\s++is\b)?+[\s|:.#=\-–]*+(?:\((?=[^()\n]{5,40}\)))?+)(" + _SPREAD_ID_NUMBER + "|" + _ID_NUMBER + ")")
# With a country between them: "Passport: United Kingdom, 1234567".
_COUNTRY_THEN_ID_RE = re.compile(
    "(" + _ID_LABEL + r"[ \t]*+[:\-–][ \t]*+(?:[A-Za-z]{2,20}+[ ,:\-–]{1,3}+){1,3})(" + _ID_NUMBER + ")")
# A number that fills a line or table cell, for when its label is in another
# one: a table with the labels along the top, or a filled-in form.
_LONE_ID_RE = re.compile(r"(?m)((?:^|(?<=\|))[ \t:]*+)(" + _ID_NUMBER + r")(?=\.?[ \t]*+(?:$|\|))")
# What says such a number may be an ID number: a label with "No" or "card", or
# one that ends its line or cell. "ID" and "IC" have other meanings, so without
# "No" or "card" they count only in a cell of their own.
_HAS_ID_LABEL_RE = re.compile(
    r"(?im)\b(?:" + _ID_NAME + r"|i\.?[cd])\b\.?(?:[ \t]*+\([^()|\n]{1,40}\))?+[\s|]*+(?:(?:card|details|no|number|num)\b|\#)"
    r"|(?:\b" + _ID_NAME + r"|(?:^|\|)[ \t]*+(?:national[ \t]++)?+i\.?[cd])\b\.?"
    r"(?:[ \t]*+\([^()|\n]{1,40}\))?+[ \t]*+(?::|[\-–][ \t]|$|\|)")
# Runs of digits with spaces, dashes, dots or brackets on one line,
# optionally after "+".
_PHONE_RE = re.compile(r"(?<![\w+])\+?\(?\d[\d \t().\-]{6,}\d(?!\w)")
_YEAR_RE = re.compile(r"(?:19|20)\d\d")
_MONTH = r"(?:0?[1-9]|1[0-2])"
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_DATE = (r"(?:(?:(?:" + _DAY + r"[/. \-])?" + _MONTH + r"[/. \-])?(?:19|20)\d\d"
         r"|(?:19|20)\d\d[/.\-]" + _MONTH + r"(?:[/.\-]" + _DAY + r")?|(?:19|20)\d\d[/\-–]\d\d)")
_DATES_RE = re.compile(_DATE + r"(?: ?[\-–|/] ?" + _DATE + ")*")
_SCORES_RE = re.compile(r"\d{1,3}\.\d{1,2}(?: \d{1,3}\.\d{1,2})*")
_EXAM_CODE_RE = re.compile(r"[A-Za-z]{2}-\d+")
_KNOWN_TERMS = TECHNICAL_SKILLS | CERTIFICATIONS | {"ml"}   # ML is read as machine learning


def _is_dates_or_scores(text):
    """Dates such as "2019 - 2023", "01.2019 - 03.2023" or "2019.01" and lists
    of scores such as "85.5 90.2" are only years and one- or two-digit groups."""
    return all(len(g) <= 2 or _YEAR_RE.fullmatch(g) for g in re.findall(r"\d+", text))


def _is_known_term(text, beside_label=False):
    """Whether it is a skill or certification with figures beside it, such as
    "EC2 5486" or "R | 10 | 8", and not an ID number such as "R 1234567".
    Straight after a label, "R 123 4567" and "R | 1 | 2 | 3 ..." are ID numbers too."""
    if not any(word.lower() in _KNOWN_TERMS for word in re.split(r"[\s|]+", text)):
        return False
    figures = re.split(r"[\s|]+", text)[1:]
    if not beside_label:
        return not (len(figures) == 1 and re.fullmatch(r"\d{7,}", figures[0]))
    if "|" in text:   # one digit to a box
        return not (len(figures) >= 7 and all(len(f) == 1 for f in figures))
    return not (re.fullmatch(r"[A-Za-z]{2} \d\d \d\d \d\d(?: ?[A-Za-z])?", text)
                or re.fullmatch(r"\d{7,}|\d{3,4} \d{3,4}(?: \d{1,4})?", " ".join(figures))
                and not any(_YEAR_RE.fullmatch(f) for f in figures))


def _id_number_or_keep(match):
    before, number = match.groups()
    digits = re.sub(r"\D", "", number)
    # 5 or more digits, so "IC design 2" is kept. Dates are kept too.
    if len(digits) < 5 or _DATES_RE.fullmatch(re.sub(r"^[A-Za-z| ]+", "", number)):
        return match.group(0)
    # The next line or cell may be about something else.
    if re.search(r"[\n|]", before) and _is_known_term(number, beside_label=True):
        return match.group(0)
    return before + REMOVED


def _full_id_or_keep(match):
    """The same, further from the label, for a whole ID number only."""
    before, number = match.groups()
    groups = re.findall(r"[A-Za-z0-9]+", number)
    if (len("".join(groups)) < 7                               # "200-301", a course code
            or number.isdigit() and number.endswith("000")     # "1500000", a budget
            or any(_YEAR_RE.fullmatch(g) for g in groups)      # "CS50 2021", "2015-16"
            or _SCORES_RE.fullmatch(number)
            or re.fullmatch(r"[A-Za-z]{2}-\d{3}(?: \d{1,3})+", number)   # "SC-900 850", an exam and its mark
            or _is_known_term(number)):
        return match.group(0)
    return _id_number_or_keep(match)


def _phone_or_keep(match):
    text = match.group(0)
    digits = re.sub(r"\D", "", text)
    if not 9 <= len(digits) <= 15:
        return text
    if _is_dates_or_scores(text):   # phone numbers always have a longer group
        return text
    code = _EXAM_CODE_RE.match(match.string, max(match.start() - 3, 0))   # "AZ-104 2021 - 2024"
    if code and code.group().lower() in CERTIFICATIONS and _is_dates_or_scores(re.sub(r"^\d+", "", text)):
        return text
    # Keep an opening bracket whose closing one is outside the match.
    if text.startswith("(") and text.count("(") > text.count(")"):
        return "(" + REMOVED
    return REMOVED


def remove_identifiers(text):
    """Remove email addresses, phone numbers, ID card numbers and
    passport-style numbers from CV text before it goes anywhere else."""
    if not text:
        return text
    # Other kinds of space and hyphen inside a number.
    text = re.sub("[\u2010-\u2012]", "-", text.replace("\u00a0", " "))
    text = _EMAIL_RE.sub(REMOVED, text)
    text = _ID_CARD_RE.sub(REMOVED, text)
    text = _LABELLED_ID_RE.sub(_id_number_or_keep, text)
    text = _COUNTRY_THEN_ID_RE.sub(_full_id_or_keep, text)
    if _HAS_ID_LABEL_RE.search(text):
        text = _LONE_ID_RE.sub(_full_id_or_keep, text)
    text = _PASSPORT_RE.sub(REMOVED, text)
    return _PHONE_RE.sub(_phone_or_keep, text)


# ---------------------------------------------------------------------------
# Page content
# ---------------------------------------------------------------------------
ROLES = {
    "ai": "Entry-level AI or machine learning practitioner",
    "ba": "Business analyst",
    "security": "Cybersecurity or ISO 27001 information security role",
}


def tips():
    """The tips panel, from CLINIC_TIPS: [{"text", "confirmed"}]. Text is
    escaped by the template."""
    out = []
    for line in (os.getenv("CLINIC_TIPS") or "").replace("\\n", "\n").splitlines():
        line = line.strip()
        if not line:
            continue
        confirmed = line.startswith("+")
        text = line[1:].strip() if confirmed else line
        if text:
            out.append({"text": text[:300], "confirmed": confirmed})
    return out[:15]
