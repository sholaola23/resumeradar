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

from backend.keyword_engine import CERTIFICATIONS, TECHNICAL_SKILLS, TERM_ALIASES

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
# Identifier removal. The rules first written for the clinic run on the text,
# then again on a copy with plain spaces and hyphens, and then the rules for
# other layouts. Each marks what goes, and all that is marked is removed, so a
# new rule can't undo an older one.
# ---------------------------------------------------------------------------
REMOVED = "[removed]"
# While the rules run, each character to remove is replaced by this one, so
# every rule sees the same positions. A run of them becomes REMOVED at the end.
_CUT = "\U000f0000"
_NAME = "\U000f0001"   # and each character of a name such as "ISO 27001" by this
_NO_WIDTH = "\u200b"
# Other kinds of space, hyphen and full-width sign, one character for one.
_PLAIN = {**dict.fromkeys([0xa0, 0x1680, *range(0x2000, 0x200b), 0x202f, 0x205f, 0x3000, 0x0d], " "),
          **dict.fromkeys([0xad, *range(0x200c, 0x2010), *range(0x202a, 0x202f), *range(0x2060, 0x206a), 0xfeff], _NO_WIDTH),
          0x2010: "-", 0x2011: "-", 0x2012: "-", 0xff0d: "-", 0xff0b: "+", 0xff08: "(", 0xff09: ")", 0xff20: "@", 0xff1a: ":", 0xff0e: "."}
# The font Inter draws some signs, and figures of equal width, with private
# characters. A PDF saved from a browser gives those instead of "-", "@" or "7".
# Icon fonts use the same ones for bullets and calendars, so they only count as
# figures when one is inside a number, and as signs when one follows a word.
_FONT_FIGURES = {0xe06b + i: figure for i, figure in enumerate("0134690123456789013469")}
_FONT_SIGNS = {start + i: sign for start, signs in (
    (0xe081, "()[]{}@-\u2013-\u2014\u2022\u25e6\u2043\u2023\u204c\u204d:,.:;<>\u2264\u2265=\u2260+-"),
    (0xee47, ":(){}[](){}[]--"), (0xee5c, "+-"), (0xee6a, "+-")) for i, sign in enumerate(signs)}
_HAS_FONT_FIGURES_RE = re.compile("[\ue06b-\ue080]{2}|[0-9][\ue06b-\ue080][0-9]")
_HAS_FONT_SIGNS_RE = re.compile("[A-Za-z0-9][" + "".join(map(chr, _FONT_SIGNS)) + "]")

# "*+", "++" and "?+" keep all they matched, so a very long run stays quick.
_EMAIL_RE = re.compile(r"(?P<n>[A-Za-z0-9._%+'\-]++(?P<at>@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})?)")
# 12-digit national ID numbers (NNNNNN-NN-NNNN, with or without separators).
_ID_CARD_RE = re.compile(r"(?<![\d+])\d{6}[- ]?\d{2}[- ]?\d{4}(?!\d)")
# Passport-style numbers: one or two letters, then 6 to 9 digits and an
# optional check letter ("S1234567D"). Capitals
# may have a space or dash before the digits ("P 12345678"); lower case
# only joined ("a12345678"), so ordinary words before a number are kept.
_PASSPORT_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:[A-Z]{1,2}[- ]?|[a-z]{1,2})\d{6,9}[A-Za-z]?(?![A-Za-z0-9])")
# A number after a label such as "Passport No:" or "NRIC", whatever its
# layout. The label is kept and the number removed.
_LABELLED_ID_RE = re.compile(
    r"(?i)(\b(?:passport|nric|ic|nin|id)(?:\s*+card)?+(?:\s*+(?:no\.?|number|num|#))?+\s*+[:.#\-]?+\s*+)"
    r"([A-Za-z]{0,2}[- ]?\d[\d \-]{3,14}\d[A-Za-z]?)(?![A-Za-z0-9])")
# Runs of digits with spaces, dashes, dots or brackets on one line,
# optionally after "+".
_PHONE_RE = re.compile(r"(?<![\w+])\+?\(?\d[\d \t().\-]{6,}\d(?!\w)")
_YEAR_RE = re.compile(r"(?:19|20)\d\d")
_YEAR_RANGE_RE = re.compile(r"(?:19|20)\d\d ?- ?(?:19|20)\d\d")


def _digits(text):
    return re.sub(r"\D", "", text)


def _is_dates_or_scores(text):
    """Dates such as "2019 - 2023", "01.2019 - 03.2023" or "2019.01" and lists
    of scores such as "85.5 90.2" are only years and one- or two-digit groups."""
    return all(len(g) <= 2 or _YEAR_RE.fullmatch(g) for g in re.findall(r"\d+", text))


_CONTACT_RE = re.compile(r"(?i)[@" + _CUT + r"]|(?<![a-z])(?:(?:tele|hand|smart)?phones?|ph|tel|t|mobile|mob|m|cell|hp|h/p|whatsapp|wa|fax|call|contact|text|sms)(?![a-z])")


def _is_round_figures(match):
    """Two or more round figures in rising order, such as "45000-60000", with
    nothing about contact details in the same line or just above."""
    if not re.fullmatch(r"[1-9]\d{1,3}[05]00(?:[ \-]{1,3}[1-9]\d{1,3}[05]00)+", match[0]):
        return False
    figures = [int(g) for g in re.findall(r"\d+", match[0])]
    line = _before(match, 120).rstrip().rpartition("\n")[2] + " " + _after(match, 120).partition("\n")[0]
    return all(a < b for a, b in zip(figures, figures[1:])) and not _CONTACT_RE.search(line)


def _cut_labelled(match):
    # Only a number with 5 or more digits counts, so "IC design 2" is kept.
    # So are the dates of a job on the next line.
    if len(_digits(match.group(2))) < 5 or "\n" in match.group(1) and _YEAR_RANGE_RE.fullmatch(match.group(2)):
        return match.group(0)
    return match.group(1) + _CUT * len(match.group(2))


def _cut_phone(match):
    text = match.group(0)
    if not 9 <= len(_digits(text)) <= 15 or _is_dates_or_scores(text) or _is_round_figures(match):   # phone numbers have a longer group
        return text
    return _CUT * len(text)


def _cut_all(match):
    return _CUT * len(match.group(0))


def _common_layouts(text):
    text = _LABELLED_ID_RE.sub(_cut_labelled, text)
    text = _ID_CARD_RE.sub(_cut_all, text)
    text = _PASSPORT_RE.sub(_cut_all, text)
    return _PHONE_RE.sub(_cut_phone, text)


# The other layouts. Each rule is a pattern whose group "n" is what goes, and a
# check that says when to keep it.
_DASH = "\\-\u2013\u2014\u2212"
_GAP = "[ \\t.()/" + _DASH + _NO_WIDTH + "]{0,4}"   # between the digits of a phone number
_END = r"(?!\d)"
_END_OF_GROUP = _END + r"(?<!\D\d(?=[A-Za-z]))(?<!\D\d\d(?=[A-Za-z]))"   # not the 5 of "5G"
_NEXT_PHONE = r"(?!" + _GAP.replace("{0,4}", "{1,4}") + r"0\d(?:" + _GAP + r"\d){7}|[ \t]{0,3}/[ \t]{0,3}\d{4}[ \-]?\d{4}(?!\d))"
_NOT_YEARS = r"(?!(?:19|20)\d\d ?[\-\u2013] ?(?:19|20)\d\d)"

# A name with a figure in it, such as "ISO 27001", "AZ-104" or "Route 53".
_NAME_WITH_FIGURE_RE = re.compile(
    r"(?i)(?<![a-z0-9])(?:(?:iso|iec|iso/iec)[ \-]?[1-9]\d{3,4}(?:[ ,/&]{1,3}(?:9001|14001|20000|22301|27001|45001)(?!\d))*+|office 365|cve-\d{4}-\d{4,7}|802\.\d\d?|"
    + "|".join(re.escape(t) for t in sorted(TECHNICAL_SKILLS | CERTIFICATIONS) if re.search(r"\d", t)) + r")(?![a-z0-9])")
# A full date, "06/2019", "06/19" or "2019 - 2023": also kept from the rules for other layouts.
_DATE_RE = re.compile(
    r"(?<![\d.\-/])(?:(?:19|20)\d\d([\-/.])(?:0?[1-9]|1[0-2])\1(?:0?[1-9]|[12]\d|3[01])|"
    r"(?:0?[1-9]|[12]\d|3[01])([\-/.])(?:0?[1-9]|1[0-2])\2(?:19|20)\d\d|"
    r"(?:0?[1-9]|1[0-2])/(?:(?:19|20)\d\d|\d\d)(?!(?: \d\d){3}(?!\d)))(?![\d/])|"
    r"(?<!\d)(?<!\d )(?:(?:0?[1-9]|[12]\d|3[01]) (?:0?[1-9]|1[0-2]) (?:19|20)\d\d(?!\d)|(?:0[1-9]|1[0-2]) (?:19|20)\d\d(?= (?:\(?0[1-9]|\+)))|"
    r"(?<!\d)(?<!\d[.\-])(?:19|20)\d\d ?[\-\u2013] ?(?:19|20)\d\d(?![\d\-])")
_SKILLS = TECHNICAL_SKILLS | CERTIFICATIONS | {"ml"}   # ML is read as machine learning

# Email addresses with accents or in other European alphabets, and spelt out:
# "jane.doe (at) example.com", "jane at example dot com" in brackets. A plain
# word before a spaced "(at)" is kept: "Engineer (at) example.com".
_LETTER = "A-Za-z\u00aa\u00ba\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u0300-\u036f\u0370-\u052f\u1e00-\u1fff"
_LOCAL = "[" + _LETTER + _NO_WIDTH + r"0-9._%+'" + "\u2019\\-]"
_WORD = "[" + _LETTER + _NO_WIDTH + "0-9\\-]{1,60}+"
_WIDE_EMAIL_RE = re.compile("(?P<n>" + _LOCAL + "++(?P<at>@(?:" + _WORD + r"\.)+[" + _LETTER + "]{2,})?)")
# Broken by the end of a line at any point after the name, once or twice.
_NEW_LINE = r"[ \t]{0,3}\n[ \t]{0,3}"
_DOMAIN_PART = r"(?:\.?" + _WORD + r"){0,5}+\.?+"
_BROKEN_EMAIL_RE = re.compile(
    "(?P<n>(?P<local>" + _LOCAL + "++)(?P<at>(?P<line>" + _NEW_LINE + ")?@(?P<domain>" + _DOMAIN_PART + "))?)"
    "(?(at)(?=(?P<one>" + _NEW_LINE + _DOMAIN_PART + ")(?P<two>" + _NEW_LINE + _DOMAIN_PART + ")?)?)")
_SPELT_EMAIL_RE = re.compile(
    "(?i)(?<!" + _LOCAL + ")(?P<n>(?P<local>" + _LOCAL + r"++)(?P<at>[ \t]{0,2}[(\[{][ \t]?at[ \t]?[)\]}][ \t]{0,2}|[ \t]{0,2}@[ \t]{0,2}\n?[ \t]{0,3})"
    + _WORD + r"(?P<dot>\.|[ \t]{0,2}[(\[{][ \t]?dot[ \t]?[)\]}][ \t]{0,2})" + _WORD + r"(?:(?P=dot)" + _WORD + "){0,3})")

_MAILBOX_RE = re.compile(r"(?i)[\s)\]}](?:g(?:oogle)?mail|outlook|hotmail|live|msn|yahoo|ymail|icloud|me|aol|proton(?:mail)?|gmx)\.[a-z.]{2,6}$")

_MAIL_ONLY_RE = re.compile(r"(?i)(?:g(?:oogle)?mail|outlook|hotmail|ymail|icloud|protonmail|gmx)\.")   # nobody means the employer

# Phone numbers: "+" and 9 to 15 digits, or 0 and 9 to 11 digits in all.
_PLUS_PHONE_RE = re.compile(r"(?<!\+)(?P<n>\+\(?\d(?:" + _GAP + _NOT_YEARS + r"\d){8}(?:" + _NEXT_PHONE + _GAP + _NOT_YEARS + r"\d){0,6})" + _END_OF_GROUP)
_ZERO_PHONE_RE = re.compile(r"(?<!\d)(?<!\d[.,])(?P<n>\(?0(?!00)\d(?:" + _GAP + r"\d){7,9})" + _END_OF_GROUP)
# Nine or more figures together that touch a word: "Tel60123456789".
_TOUCHING_PHONE_RE = re.compile(r"(?<!\d)(?P<n>\d{9,15})(?=[^\W\d_])|(?<=[A-Za-z])(?P<m>\d{9,15})" + _END)
# "555-123-4567" and "7700 900123" beside other figures.
_SHAPED_PHONE_RE = re.compile(
    r"(?<!\d)(?<!\d[.,])(?P<n>\(?\d{3}\)?[ .\-\u2013]{1,2}\d{3}[ .\-\u2013]\d{4}|7\d{3}[ \-\u2013]\d{3} ?\d{3}|[6-9]\d{4} \d{5}|(?<!\w)[1-9]\d{8,11}(?!\w|[.,]\d))" + _END)
# After a label. "Mobile", "Cell" and "HP" need a colon or "No", because they
# have other meanings.
_NO = "n[o\u00ba\u00b0]"
# Whatever is between a label and its number: ":", dots, a bracket or quotes.
_MARKS = r"(?:[^\w\n+%\u00a3$\u20ac" + _CUT + _NAME + "]|_){0,60}+"
_PHONE_LABEL = (r"(?P<label>(?i:(?<![a-z])(?:(?:telephone|tel|(?:hand)?phone|whatsapp|fax|landline|contact(?=[ \t]{1,3}n))\.?(?:[ \t]{0,3}(?:" + _NO + r"|number))?+"
                r"|(?:mobile|mob|cell|hp|h/p)(?:[ \t]{0,3}(?:phone|" + _NO + r"|number)|(?=[ \t]{0,3}[.:#(])))(?:[ \t]{0,3}\([^()|\d\n]{1,20}\))?+)"
                + _MARKS.replace("]|_", "(]|_") + r"\n{0,2}[ \t|]{0,3})")
_LABELLED_PHONE_RE = re.compile(_PHONE_LABEL + r"(?P<n>\+?\(?\d(?:" + _GAP + _NOT_YEARS + r"\d){6}(?:" + _NEXT_PHONE + _GAP + _NOT_YEARS + r"\d){0,8})" + _END_OF_GROUP)
# More after it: "9123 4567 / 8123 4567".
_AND = r"[ \t]{0,3}(?:[/,;&]|or|and)[ \t]{0,3}"
_NEXT_NUMBER = r"(?!(?:19|20)\d\d[ \-]?(?:19|20)\d\d)\d{4}[ \-]?\d{4}(?!\d)"
_SECOND_PHONE_RE = re.compile("(?<=" + _CUT + ")" + _AND + "(?P<n>" + _NEXT_NUMBER + "(?:" + _AND + _NEXT_NUMBER + "){0,4})"
                              r"(?![/%]|[ \t](?!(?:mobile|mob|cell|home|work|office|whatsapp|fax)(?![a-z]))[a-z]{3}|[.,]\d)")
_BOXED_PHONE_RE = re.compile(_PHONE_LABEL + r"(?P<n>\+?\d(?:[ \t]{0,3}\|[ \t]{0,3}\d(?!\d)){7,14})")
# In pairs: "06 12 34 56 78".
_PAIRS_PHONE_RE = re.compile(
    r"(?<!\d)(?<!\d[.,])(?P<n>(?:\+\d{2,3}" + _GAP + r"(?:\(0\) ?)?\d?|\(?0[1-9]\)?)([ ./" + _DASH + _NO_WIDTH + r"]{1,3})\d\d(?:\2\d\d){3})" + _END)
# Running on to the next line.
_WRAPPED_PHONE_RE = re.compile(
    r"(?m)(?P<n>(?:(?<![\w+])\+\d{2}" + _GAP + r"\d{2,4}|(?<!\d)07\d{3})[ \t]{0,3}\n[ \t]{0,3}\d{3}[ \-]?\d{3})(?=[ \t]{0,8}$)")
# Broken by the end of a line at a space or after a hyphen.
_BROKEN_PHONE_RE = re.compile(
    r"(?<![\w+])(?<!\d[.,/])(?P<n>(?P<start>(?:\+\(?|\(?0)\d(?:" + _GAP + r"\d){1,8}\)?)(?P<dash> ?[." + _DASH + r"])?[ \t]{0,3}\n[ \t]{0,3}" + _NOT_YEARS
    + r"(?P<rest>\d{1,4}(?:" + _GAP + r"\d){0,11}))" + _END + r"(?(dash)|(?![%/]|[.,]\d))")
_TIMES_RE = re.compile(r"(?:[01]\d|2[0-4])[0-5]\d ?[" + _DASH + r"/] ?(?:[01]\d|2[0-4])[0-5]\d(?!\d)")

# ID numbers.
_BROKEN_DASH = " ?[" + _DASH + _NO_WIDTH + r"]{1,2} ?(?:[ \t]{0,2}\n[ \t]{0,3})?"   # the line may end after it
_WIDE_ID_CARD_RE = re.compile(r"(?<![\d+])(?P<n>\d{6}" + _BROKEN_DASH + r"\d\d" + _BROKEN_DASH + r"\d{4})" + _END)
# A National Insurance number: two letters that can start one (or the usual
# example, QQ), six digits in pairs and the last letter.
_NI_GAP = "(?: ?[" + _DASH + "] ?|[ \\t]{1,3})?"
_NI_RE = re.compile(r"(?<![A-Za-z0-9])(?P<n>(?:QQ|[ABCEGHJ-PRSTW-Z][ABCEGHJ-NPRSTW-Z])" + _NI_GAP
                    + r"(?:\d\d" + _NI_GAP + r"){3}[A-D])(?![A-Za-z0-9+#])")
# A passport number that touches a word: "A1234567British".
_TOUCHING_PASSPORT_RE = re.compile(
    r"(?P<n>(?<![A-Za-z0-9])[A-Z]{1,2}\d{7,9}(?=[A-Z][a-z]{2})|(?<=[a-z])[A-Z]{1,2}\d{7,9}(?!\d))")
# What a label can be: "Passport No:", "I.C. number (if any)", "NINO".
_ID_WORD = (r"(?:pass?port|nric|mykad|kad pengenalan|k/p|(?<=no )kp|(?<=no\. )kp|nino?|national insurance|ni(?=[ \t|]{0,3}(?:no|num|:|\||[a-z]{2} ?\d\d ))"
            r"|(?:identity|identification)(?=[ \t|]{0,3}(?:card|document|no|num|\#|:)))")
_WORD_ENDS = r"(?![a-z]{3}|[a-z]{1,2}+(?! ?\d))"   # or a number straight after: "PassportA1234 5678"
_SHORT_ID_WORD = r"(?:id|i/c|i\.?c\.?)"
_IN_BRACKETS = r"(?:[ \t]{0,3}\([^()|\n]{1,40}\))?+"
_ID_NUMBER_WORD = r"(?:card|document|details|holder|" + _NO + r"|number|num|\#|\u2116)" + _WORD_ENDS
_ID_LABEL = (r"(?i:(?<![a-z])(?:" + _ID_WORD + "|" + _SHORT_ID_WORD + ")" + _WORD_ENDS + _IN_BRACKETS
             + r"(?:[ \t|]{0,3}" + _ID_NUMBER_WORD + r"\.?){0,2}+" + _IN_BRACKETS + r"(?:[ \t]is(?![a-z]))?+)")
_AFTER_ID_LABEL = _MARKS + r"\n{0,3}" + _MARKS
# The number: digits in groups ("1234 5678", "12.345.678") or with letters
# among them ("C01X00T47").
_ID_NUMBER = (r"(?:[A-Za-z]{2}[ \-]?\d\d[ \-]?\d\d[ \-]?\d\d[ \-]?[A-Da-d]|[A-Za-z]{0,2}[ \-]?\d(?:(?:[ .\-\u2013" + _NO_WIDTH + r"]{0,3}|-[ \t]{0,2}\n[ \t]{0,3})" + _NOT_YEARS + r"\d){4,19}[A-Za-z]?"
              r"|(?=(?:[A-Za-z]{0,9}\d){2})[A-Za-z0-9]{6,24}|(?-i:(?=[A-Z]*\d)[A-Z0-9]{6,24}))(?![A-Za-z0-9%])")
_WIDE_LABELLED_ID_RE = re.compile("(?P<label>" + _ID_LABEL + ")(?P<gap>" + _AFTER_ID_LABEL + ")(?P<n>" + _ID_NUMBER + ")")
_ENDS_WITH_ID_LABEL_RE = re.compile(_ID_LABEL + "(?P<gap>" + _AFTER_ID_LABEL + r")\Z")
_COUNTRY_THEN_ID_RE = re.compile(_ID_LABEL + r"[ \t]{0,3}[:\-\u2013|/][ \t]{0,3}(?:[A-Za-z]{2,20}+[ ,:|\-\u2013]{1,3}){1,3}(?P<n>" + _ID_NUMBER + ")")
# One box to a digit or group: "Passport No | 1 | 2 | 3 ..."
_BOXED_ID_RE = re.compile(_ID_LABEL + _AFTER_ID_LABEL + r"(?P<n>(?:[A-Za-z]{1,2}[ \t]{0,3}\|[ \t]{0,3})?\d{1,4}"
                          r"(?:[ \t]{0,3}\|[ \t]{0,3}\d{1,4}(?![A-Za-z0-9.%/])){2,24}(?:[ \t]{0,3}\|[ \t]{0,3}[A-Za-z](?![A-Za-z0-9+#]))?)")
# A number that fills a line or table cell, for when its label is in another
# one: a table with the labels along the top, or a filled-in form.
_LONE_ID_RE = re.compile(r"(?mi)(?:^|(?<=\|))[ \t]{0,8}(?P<n>" + _ID_NUMBER + r")(?=\.?[ \t]{0,8}(?:$|\||[,;(]?[ \t]?(?:exp|valid|issue)))")
_NOT_ANSWERED = r"(?!\.?[ \t]{0,3}[:\-\u2013][ \t]{0,3}[^\s:|][^\n:|]{0,60}(?:$|\|))"   # "Passport: British" is
# A label with "No", one with ":" or a cell after it, or one that starts its
# line or cell. "Checked passport details" is not a label.
_ID_LABEL_ALONE_RE = re.compile(
    r"(?im)(?<![a-z])(?:" + _ID_WORD + "|" + _SHORT_ID_WORD + ")" + _IN_BRACKETS + r"[ \t|]{0,3}(?:(?:card|document)[ \t]{0,3})?(?:" + _NO
    + r"|number|num|\#|\u2116)" + _WORD_ENDS + _NOT_ANSWERED
    + "|(?<![a-z])" + _ID_WORD + _IN_BRACKETS + r"(?=[ \t]{0,3}[:|\-\u2013])" + _NOT_ANSWERED
    + r"|(?:^|\|)[ \t]{0,3}(?:national |no\.? ?)?(?:" + _ID_WORD + "|" + _SHORT_ID_WORD + ")" + _IN_BRACKETS
    + r"(?:[ \t]{0,3}(?:card|document|details))?(?=[ \t]{0,3}[:|\-\u2013]|" + _MARKS + "(?:$|" + _CUT + "))" + _NOT_ANSWERED)
_ANSWER_RE = re.compile(_MARKS + r"(?P<line>\n{0,3})" + _MARKS + "(?P<n>" + _CUT + "+)")


def _before(match, length):
    return match.string[max(match.start() - length, 0):match.start()]


def _after(match, length):
    return match.string[match.end():match.end() + length]


def _is_name(match):
    """Not the start of an ID number: "Passport No: S3 1234567"."""
    label = _ENDS_WITH_ID_LABEL_RE.search(_before(match, 60))
    more = r"[ \-]?\d{6}" if label and re.search(r"[\n|,;]", label["gap"]) else r"(?![ \-]?(?:19|20)\d\d(?!\d))(?:[ \-]?\d){3}"
    return not (label and re.match(more, _after(match, 7)))


# "React.js" and "B.Sc" are not part of an email address.
_WORK_WORD_RE = re.compile(r"(?i).+\.js|q[1-4][.\-]?(?:19|20)\d\d|(?:b|m)\.(?:sc|a|tech|eng?|com|ed|phil|b\.a|res)|ph\.d|ll\.[bm]")


_OTHER_SPELLING_RE = re.compile("(?i)" + "|".join(alias for aliases in TERM_ALIASES.values() for alias in aliases))   # "K8s"


def _is_work_word(word):
    word = word.lower()
    return (word in _SKILLS or re.sub(r"\.net$|-?\d{1,2}(?:\.\d{1,2})?$", "", word) in _SKILLS   # "Python3"
            or bool(_WORK_WORD_RE.fullmatch(word) or _OTHER_SPELLING_RE.fullmatch(word)))


def _is_work_before_at(match):
    """The word before the @ is a skill, or the end of one such as "Power BI"."""
    words = (_before(match, 60).rpartition("\n")[2] + match["local"]).split()
    return any(_is_work_word(" ".join(words[-size:])) for size in range(1, 6))


def _has_domain(match):
    return bool(match["at"])


_MORE_WORDS_RE = re.compile(r"[ \t]{1,3}[a-z]")
_SENTENCE_RE = re.compile(r"[ \t]{1,3}[\w&]|/[A-Z]")


def _is_broken_email(match):
    """The group the address ends with. It goes on to the next line until it
    has a full domain, unless a skill or a plain word starts there."""
    if not match["at"]:
        return False
    if match["line"] and (re.fullmatch("[A-Z][a-z]+", match["local"]) or _is_work_before_at(match)):
        return False   # "Engineer", then "@acme.com"
    domain, last = match["domain"], "at"
    for line in ("one", "two"):
        if re.search(r"[^.]\.[" + _LETTER + "]{2,}$", domain):
            break
        part = (match[line] or "").strip()
        if not part or _is_work_word(part) and (part != part.lower() or "." in part):   # "Engineer@acme", then "Node.js"
            return False
        if domain.endswith(".") and "." not in part and (
                line == "one" and not domain[0].isupper() and re.fullmatch("[A-Z][a-z]+", part)
                or part != part.lower() and part.lower() not in ("com", "org", "net", "co", "uk", "ac", "edu")
                and _SENTENCE_RE.match(match.string, match.end(line))   # "Intern@Acme.", then "Led a team"
                or len(part) > 6 and _MORE_WORDS_RE.match(match.string, match.end(line))):   # "at acme.", then "Maintained the site"
            return False
        domain, last = domain + part, line
    return last if re.search(r"[^.]\.[" + _LETTER + "]{2,}$", domain) else False


def _is_spelt_email(match):
    local, domain = match["local"], match["n"][len(match["local"]) + len(match["at"]):]
    if _is_work_before_at(match) or local.endswith(".") or not re.search(r"[^\W\d_]", local):   # "Node.js (at) Booking.com", "2019-2021 @ example.com"
        return False
    if match["dot"] != "." or _MAIL_ONLY_RE.match(domain):
        return True
    if local.isalpha() and domain[0].isupper():   # "Engineer (at) Booking.com"
        return False
    joined = match["at"] in ("(at)", "[at]", "{at}")
    return joined or bool(re.search(r"[.\d_]", local) or _MAILBOX_RE.search(match["n"]))


def _is_phone(match):
    number = match["n"]
    # the end of "10 000 000", a date, or a reference such as "001/2019/0045"
    if number.startswith("000") or re.match(r"\d\d/\d\d/\d\d(?!\d)|0[01]?\d/(?:19|20)\d\d/", number):
        return False
    return not (_is_dates_or_scores(number) or _TIMES_RE.match(number))


_PLAIN_WORD_RE = re.compile(r"[ \t]{1,3}(?!(?:e-?mail|mobile|mob|cell|home|work|office|tel|phone|linkedin|github|or|and)(?![a-z]))[a-z]{2,}(?![\w.:/@\-])")


def _is_broken_phone(match):
    """Where it ends: the figures after it on its last line are not part of it."""
    start, rest = match["start"], match["rest"]
    while " " in rest.strip() or "\t" in rest.strip():
        shorter, last = re.fullmatch(r"(?s)(.*\d)\D+(\d+)", rest).groups()
        if len(_digits(start + rest)) <= 13 and not (_YEAR_RE.fullmatch(last) and len(_digits(start + shorter)) >= 9):
            break
        rest = shorter
    number = {"n": start + " " + rest}
    in_pairs = start[0] == "+" and len(re.findall(r"\d+", start + " " + rest)) > 4   # "+33 6 12", then "34 56 78"
    if not (_is_plus_phone(number) if start[0] == "+" else _is_phone(number)) or not in_pairs and _is_dates_or_scores(start) and _is_dates_or_scores(rest):
        return False
    if _TIMES_RE.match(start) or re.match(r"\+\d{1,3} 000", start):
        return False
    if _COUNTED_RE.match(_after(match, 20)):   # "4500 users"
        return False
    if start[0] != "+":
        figures = re.search(r"(?:\d" + _GAP + ")*$", _before(match, 24))[0]
        figures = re.sub(r"^(?:19|20)\d\d(?!\d)", "", figures)
        if _is_dates_or_scores(start) or len(_digits(figures + start)) >= 9 and figures:   # a date, or the end of a full number
            return False
    if start.isdigit() and rest.isdigit() and (
            _YEAR_RE.fullmatch(rest) or len(start + rest) != 11 and _PLAIN_WORD_RE.match(match.string, match.start("rest") + len(rest))):
        return False   # "Certificate 0123456", then "2019" or "350 suppliers"
    size = len(_digits(start.replace("(0)", "")))
    if size > 9 or size == 9 and not (len(rest) == 3 or start[0] == "+" and re.fullmatch(r"\d{4}", rest) and not _YEAR_RE.fullmatch(rest)):
        return False   # it may be all there
    return 9 <= len(_digits(start + rest)) <= 13 and match.start("rest") + len(rest)


def _is_touching_phone(match):
    # "USD150250000" and "150000000GBP" are money.
    number, before, after = match["n"] or match["m"], _before(match, 4), _after(match, 4)
    if number.startswith("0"):
        return True
    code = re.search(r"(?<![A-Za-z])[A-Z]{3}$", before) or re.match(r"[A-Z]{3}(?![A-Za-z])", after)
    return not (number.endswith("000") or code and code[0] not in ("TEL", "FAX", "MOB"))


def _is_shaped_phone(match):
    """Not part of a row of figures: "850 920 1050 1200"."""
    if " " not in match["n"] or not re.fullmatch(r"[\d ]+", match["n"]):
        return not match["n"].endswith("000")
    before, after = _before(match, 14), _after(match, 14)
    same = r"(?:\d{3} \d{3} \d{4}|7\d{3} \d{3} ?\d{3})"
    return not (re.search(r"\d $", before) and not re.search(same + " $", before)
                or re.match(r" \d", after) and not re.match(" (?:" + same + r"|(?:19|20)\d\d)(?!\d)", after))


def _is_plus_phone(match):
    number = match["n"]
    groups = re.findall(r"\d+", number)
    if re.match(r"\+\d{1,3} 000 000(?!\d)|\+\d{1,3} \d{3} ?[/\-\u2013] ?\d{1,3} \d{3}$", number):   # "+12 000\u201315 000 users"
        return False
    return not _is_dates_or_scores(number) or not any(_YEAR_RE.fullmatch(g) for g in groups) and len(groups) > 4


_COUNTED_RE = re.compile(r"[ \t](?:users|downloads|installs|messages|calls|customers|visits?|sessions|views|records|orders|units|sales|tickets|staff|people|students|patients|hours|products|items|pages)(?![A-Za-z])")


def _is_labelled_phone(match):
    number = match["n"]
    after = _after(match, 12)
    if len(_digits(number)) < 9 and _COUNTED_RE.match(after):
        return False
    word_after = re.match(r"[ \t](?:[a-z]{3}|an? [a-z])", after)
    if len(_digits(number)) < 9 and not number.startswith(("0", "+", "(")):   # may be a figure: "Phone: 1250000 calls"
        if word_after and (":" not in match["label"] or number.endswith("000")) or number.endswith("000") and (
                ":" not in match["label"] or len(number) == 7):
            return False
    if _is_dates_or_scores(number):
        return bool(_PAIRS_PHONE_RE.fullmatch(number)) or ":" in match["label"] and bool(re.fullmatch(r"\d\d(?:[ .\-/]\d\d){3,4}", number))
    return True


def _is_boxed_phone(match):
    # "Telephone | 5 | 4 | 5 ..." is a row of ratings.
    return match["n"][0] in "0+" or bool(re.search(r"(?i)no|num|:", match["label"]))


_MARKS_BEFORE_RE = re.compile(r"(?i)\b(?:marks|grades?|results|scores?|modules?)[\W\d]*$")


def _is_pairs_phone(match):
    if match["n"][0] != "+" and _MARKS_BEFORE_RE.search(_before(match, 40)):   # "Scores 07 85 90 78 92"
        return False
    # Days, months, short scores and ages are mostly 31 or less.
    return match["n"].startswith("+") or any(int(g) > 31 for g in re.findall(r"\d+", match["n"]))


def _starts_with_skill(number):
    """"R 5486 10" and "SC-900 850" are a skill or an exam with its figures.
    "R 1234567" is an ID number."""
    if re.fullmatch(r"[A-Za-z]{2}-\d{3}(?: \d{1,3})+", number):
        return True
    first, _, figures = number.partition(" ")
    return first.lower() in _SKILLS and not re.fullmatch(r"\d{7,}|(?:\d\d ?){3}[A-Za-z]", figures)


def _is_date_time_or_mark(number):
    """"01.05.16", "0900-1700" or "3.51"."""
    return bool(re.search(r"(?<![\d.])\d{1,2}\.\d{1,2}\.(?:\d{4}|\d\d)(?![\d.])", number) or _TIMES_RE.match(number)
                or re.search(r"(?<![\d.])\d{1,3}\.\d{1,2}(?![\d.])", number))


def _is_mixed(number):
    """Letters among the figures, and not a number with a letter or two in front."""
    return number.isalnum() and not re.fullmatch(r"[A-Za-z]{0,2}\d+[A-Za-z]?", number)


_ENDS_WITH_NO = r"(?i)(?:" + _NO + r"|number|num|[#\u2116:])[\W_]*$"


def _is_labelled_id(match):
    number, after = match["n"], _after(match, 3)
    if "," in match["gap"] and re.match(r"[ \t](?!exp|valid|iss|and |until)[a-z]{3}", _after(match, 7)):   # "Issued ID, 1250450 cards"
        return False
    if _is_mixed(number):   # "Passport C4VKLFTK9", but not "IC design" words such as "IC STM32F4"
        if match["gap"].strip(" \t:") and "\n" not in match["gap"] and re.fullmatch(r"[A-Za-z]{3,}\d{1,4}", number) and not re.search(_ENDS_WITH_NO, match["label"] + match["gap"]):
            return False   # "UK passport / Windows10"
        if "\n" in match["gap"] and not re.search(_ENDS_WITH_NO, match["label"] + match["gap"]):
            return _is_lone_id(match)   # "British passport", then "Windows10"
        return len(_digits(number)) >= 5 or ":" in match["gap"] or not re.fullmatch("(?i)" + _SHORT_ID_WORD + "|ni", match["label"].strip())
    if len(_digits(number)) < 5 or _is_dates_or_scores(number) and _YEAR_RE.search(number) or _is_date_time_or_mark(number):
        return False
    if "\n" in match["gap"] or "|" in match["gap"]:   # the next line or cell may be about something else
        if len(_digits(number)) < 7 and _starts_with_skill(number):
            return False
    if not number.isdigit():
        return True
    # "PAYE and National Insurance", then "25000 employees": a National
    # Insurance number has letters in it.
    if re.fullmatch(r"(?i)(?:national insurance|ni)[\s|:]*", match["label"] + match["gap"]):
        return False
    return len(number) >= 7 or not (re.match(r"[ \t][a-z]{2}", after) or number.endswith("000"))


def _is_lone_id(match):
    """Further from the label, so only a number long enough to be an ID and
    not one that reads as years, scores, a round figure or a skill."""
    number = match["n"]
    groups = re.findall(r"[A-Za-z0-9]+", number)
    years = [g for g in groups if _YEAR_RE.fullmatch(g)]
    if years and (len(years) == len(groups) or not re.fullmatch(r"[A-Za-z]?\d{4} \d{4}", number)):   # "1860 2046" can be an ID
        return False
    if _is_mixed(number) and len(number) >= 8 and re.fullmatch(r"[A-Z]+\d+[A-Z]+\d[A-Z0-9]*", number):   # "C4VKLFTK9"
        return True
    return not (len("".join(groups)) < 7 or len(_digits(number)) < 5 or number.isdigit() and number.endswith("000")
                or _is_date_time_or_mark(number) or _starts_with_skill(number) or re.search(r"[a-z]{2}", number)   # "windows11server2019"
                or number.count(".") == 3 and all(g.isdigit() and int(g) < 256 for g in groups))   # "10.20.30.40"


def _answer(label):
    """What was removed straight after a label: the next cell, the line below,
    or in a table the same column of the row below."""
    text = label.string
    answer = _ANSWER_RE.match(text, label.end(), label.end() + 200)
    if answer and not answer["line"]:
        return answer
    row = _before(label, 500).rpartition("\n")[2] + label[0].rstrip("| \t")
    line_end = text.find("\n", label.end(), label.end() + 500)
    if line_end < 0 or "|" not in row and "|" not in text[label.end():line_end]:
        return answer
    return re.compile(r"(?P<line>\n)(?:[^|\n]{0,200}\|){" + str(row.count("|")) + "}" + _MARKS + "(?P<n>" + _CUT + "+)").match(text, line_end)


def _is_unanswered(label, text):
    """No ID number was removed straight after this label. An email address or
    phone number there answers another one."""
    answer = _answer(label)
    if not answer:
        return True
    was = text[slice(*answer.span("n"))]
    if _CUT in was:   # an earlier run took it out
        return False
    # On the next line, figures alone may be a phone number.
    return "@" in was or bool(answer["line"]) and not re.search("[A-Za-z]", was) and not _WIDE_ID_CARD_RE.fullmatch(was)


def _is_id_after_country(match):
    # "Passport: processed 1250450 applications"
    return _is_lone_id(match) and not re.match(r"[ \t](?!exp|valid|iss|and |until)[a-z]{3}", _after(match, 7))


def _is_boxed_id(match):
    groups = re.findall(r"\d+", match["n"])
    return not all(_YEAR_RE.fullmatch(g) for g in groups) and (
        len("".join(groups)) >= 7 or bool(re.match(r"[A-Za-z]{2}\W", match["n"])) and [len(g) for g in groups] == [2, 2, 2])


def _is_ni(match):
    # "ML 10 20 30 C 8" is a row of skills and ratings.
    # Two such rows together, or one after "marks", are exam marks and grades.
    number = match["n"]
    if not number[2].isspace():
        return True
    before, after = _before(match, 40), _after(match, 40)
    row = r"[A-Z]{2}(?:[ \t]{1,3}\d\d){3}[ \t]{1,3}[A-Z](?![A-Za-z0-9])"
    rows = re.findall(row + r"(?=[\s,;|]*$)", before) + re.findall(r"^[\s,;|]*(" + row + ")", after)
    return not (any(other != number for other in rows) or _MARKS_BEFORE_RE.search(before) or number[:2].lower() in _SKILLS and re.match(r"[ \t|]{1,4}\d{1,2}(?!\w)", after))


def _is_touching_passport(match):
    return not match["n"].endswith("000")


_OTHER_LAYOUTS = (
    (_BROKEN_PHONE_RE, _is_broken_phone), (_PAIRS_PHONE_RE, _is_pairs_phone), (_PLUS_PHONE_RE, _is_plus_phone), (_ZERO_PHONE_RE, _is_phone),
    (_TOUCHING_PHONE_RE, _is_touching_phone), (_SHAPED_PHONE_RE, _is_shaped_phone), (_LABELLED_PHONE_RE, _is_labelled_phone), (_SECOND_PHONE_RE, _is_phone),
    (_BOXED_PHONE_RE, _is_boxed_phone), (_WRAPPED_PHONE_RE, bool), (_WIDE_ID_CARD_RE, bool), (_NI_RE, _is_ni),
    (_TOUCHING_PASSPORT_RE, _is_touching_passport), (_WIDE_LABELLED_ID_RE, _is_labelled_id),
    (_COUNTRY_THEN_ID_RE, _is_id_after_country), (_BOXED_ID_RE, _is_boxed_id),
    (_PASSPORT_RE, bool))   # again, for one that a phone number ran into


def _masked(text, spans, char):
    out, at = [], 0
    for start, end in spans:
        out += text[at:start], char * (end - start)
        at = end
    return "".join(out) + text[at:]


def _spans(pattern, is_one, text):
    groups, found = pattern.groupindex, []
    for match in pattern.finditer(text):
        last = is_one(match)   # or the group or place where the run ends
        if last:
            start, end = match.span("m" if "m" in groups and match["m"] else "n" if "n" in groups else 0)
            start, end = max(start, found[-1][1] if found else 0), match.end(last) if isinstance(last, str) else last if type(last) is int else end
            if start < end:
                found.append((start, end))
    return found


def _with_font_signs(text):
    if _HAS_FONT_FIGURES_RE.search(text):
        text = text.translate(_FONT_FIGURES)
    return text.translate(_FONT_SIGNS) if _HAS_FONT_SIGNS_RE.search(text) else text


def remove_identifiers(text):
    """Remove email addresses, phone numbers, ID card numbers and
    passport-style numbers from CV text before it goes anywhere else."""
    if not text:
        return text
    # What an earlier run took out still answers its label.
    original = text.replace(REMOVED, _CUT * len(REMOVED))
    text = _with_font_signs(original)   # for the rules to read: what stays is never changed
    plain = text.translate(_PLAIN)
    cut = bytearray(len(text))

    def mark(pattern, is_one, source):
        found = _spans(pattern, is_one, source)
        for start, end in found:
            cut[start:end] = b"\1" * (end - start)
        return _masked(source, found, _CUT)

    raw, rest = mark(_EMAIL_RE, _has_domain, text), mark(_WIDE_EMAIL_RE, _has_domain, plain)
    rest = mark(_EMAIL_RE, _has_domain, rest)
    rest = mark(_BROKEN_EMAIL_RE, _is_broken_email, rest)
    rest = mark(_SPELT_EMAIL_RE, _is_spelt_email, rest)
    # A name with a figure in it always stays, and no rule reads its figure.
    names = _spans(_NAME_WITH_FIGURE_RE, _is_name, rest)
    raw, rest = _masked(raw, names, _NAME), _masked(rest, names, _NAME)
    for found in {_common_layouts(raw), _common_layouts(rest)}:
        for run in re.finditer(_CUT + "+", found):
            cut[run.start():run.end()] = b"\1" * (run.end() - run.start())
    rest = _masked(rest, _spans(_DATE_RE, bool, rest), _NAME)
    for pattern, is_one in _OTHER_LAYOUTS:
        rest = mark(pattern, is_one, rest)   # so the next rule doesn't join what is left to it
    rest = _masked(rest, [run.span() for run in re.finditer(b"\1+", bytes(cut))], _CUT)
    if any(_is_unanswered(label, plain) for label in _ID_LABEL_ALONE_RE.finditer(rest)):
        mark(_LONE_ID_RE, _is_lone_id, rest)

    out, at = [], 0
    for run in re.finditer(b"\1+", bytes(cut)):
        start, end = run.span()
        if text[start] == "(" and ")" not in text[start:end]:   # its other half stays too
            start += 1
        out += original[at:start], REMOVED
        at = end
    return "".join(out) + original[at:]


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
