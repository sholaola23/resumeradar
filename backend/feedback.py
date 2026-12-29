"""
"Was this useful?" comments for ResumeRadar.

The Yes/No votes are plain funnel counters (feedback_yes / feedback_no in
funnel_metrics). This module holds only the optional free-text comment.

What is stored, and nothing else: the comment text (cleaned, 500 characters at
most), the UTC date, whether the vote was Yes, and whether the visitor ticked
"may quote". No IP address, journey ID, scan ID, score, email or CV text is
stored with a comment, so a comment cannot be tied back to a person or a scan.

Redis key: resumeradar:feedback:{YYYY-MM-DD} (list of JSON strings)
TTL: 90 days, the same as the funnel counters.
"""

from datetime import datetime, timezone, timedelta
import json
import re
import unicodedata

_PREFIX = "resumeradar:feedback:"
_TTL = 90 * 86400
MAX_COMMENT_CHARS = 500
MAX_COMMENTS_PER_DAY = 200  # bounds Redis memory if someone floods the form

# Links and emails are found one whitespace-separated word at a time, in a
# single pass over each word, so the work grows in step with the length.
#
# A word holding "@", "://" or starting "www." is removed whole. Otherwise any
# run like "janedoe.dev", "Jane.Me", "janedoe.рф", "janedoe.भारत" or
# "linkedin.com/in/x" is a domain: dot-separated parts whose last part is 2 to
# 24 letters in any script (combining vowel signs included) or a punycode
# "xn--" part. There are over a thousand top-level domains, so no list is
# kept. Known tech names are the only exception. Over-removing a missing space
# ("useful.Thanks") is harmless; keeping a personal site is not. Underscores
# count as breaks ("_janedoe.dev_").
# Tech names and degree abbreviations that look like domains.
_TECH_NAMES = frozenset({"asp.net", "vb.net", "ado.net", "socket.io",
                         "b.sc", "m.sc", "b.eng", "m.eng", "b.tech", "m.tech", "m.phil", "b.ed"})
# Full stops that NFKC leaves alone: ideographic and halfwidth ideographic.
_DOTS = str.maketrans({"\u3002": ".", "\uff61": "."})
# Phone numbers. Each pattern below marks what goes and everything marked is
# removed. Not every number can be told from an ordinary figure, so the privacy
# page says "most". Where the two look alike, losing a figure from a comment
# does less harm than keeping someone's number.
#
# Nine or more digits with plain spaces, dots, brackets or hyphens.
_PHONE = re.compile(r"\+?\(?\d(?:[\s().-]{0,2}\d){8,}")
# What people put between the digits: any dash, slash, comma, dot, bullet or
# bracket. In _DIALLED it can be any mark except money, "%" and "+".
_DASHES = "\\-\u2010-\u2015\u2212"
_BETWEEN = r"[\s.,()\[\]/\\|_*~\u00b7\u2022" + _DASHES + "]"
_GAP = _BETWEEN + "{0,4}"
_GAP_NO_LIST = "(?:(?!, )" + _BETWEEN + "){0,4}"  # "512, 340, 275" is a list
_ANY_GAP = r"(?:[^\w\u00a3$\u20ac\u20a6%+]|_){0,4}"
_NEW_NUMBER = r"(?<!\d)(?<!\d[.,/" + _DASHES + "])"
# "+" and 8 or more digits, or 0 and 9 or more in all. A list that opens with
# a date or time ("09/2019 - 12/2023") looks the same, so dates are set aside.
_DIALLED = re.compile(r"(?<!\+)\+\(?\d(?:" + _ANY_GAP + r"\d){7,}|(?<!\d)(?<!\d[.,])0\d(?:" + _ANY_GAP + r"\d){7,}")
# The rest also have to pass _is_ordinary. Nine or more digits with no 0 or "+"
# in front, and eight digits together or in two fours.
_LONG = re.compile(_NEW_NUMBER + r"[1-9](?:" + _GAP_NO_LIST + r"\d){8,}")
_EIGHT = re.compile(_NEW_NUMBER + r"\d{4}(?:" + _BETWEEN + r"|\)\s|\s[/" + _DASHES + r"]\s)?\d{4}(?!\d|[.,]\d)")
# Seven or more digits soon after a word such as "call" or "mobile". A time may
# come between ("call after 6pm on ..."). "Number of" is a count.
_AFTER_PHONE_WORD = re.compile(
    r"(?i)(?<![^\W\d_])(?:(?:call|ring|text|sms|(?:tele)?phone|tel|mobile|mob|cell|whats ?app|hp|fax|landline|contact|number(?! of\b))"
    r"(?![^\W\d_])(?:[^\d+]|\d{1,2}(?=\s?[ap]m|:)){0,30}|tel)(?P<n>\+?\(?\d(?:" + _GAP_NO_LIST + r"\d){6,})")
# Dates, times, and ranges of them, which are never part of a phone number. A
# month and year is not one if more follows it.
_MONTH = r"(?:0?[1-9]|1[0-2])"
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_CLOCK = r"(?:[01]\d|2[0-3])[0-5][05]"
_RANGE = r"\s?[/" + _DASHES + r"]\s?"
_DATE = re.compile(
    r"(?<!\d)(?<!\d[.,:/-])(?:(?:19|20)\d\d([-/.])" + _MONTH + r"\1" + _DAY + "|"
    + _DAY + r"([-/.])" + _MONTH + r"\2(?:(?:19|20)\d\d|\d\d)|"
    + _MONTH + r"([-/.])(?:19|20)\d\d(?!\3\d)|(?:19|20)\d\d([-/.])(?:0[1-9]|1[0-2])(?!\4\d)|"
    + _MONTH + r"/\d\d\s?[" + _DASHES + r"]\s?" + _MONTH + r"/\d\d|"
    + _CLOCK + _RANGE + _CLOCK + "(?!" + _RANGE + r"\d)|"
    + _MONTH + r"([-/.])" + _DAY + r"\5(?:19|20)\d\d|(?:[01]?\d|2[0-3]):[0-5]\d:[0-5]\d|"
    r"(?:[01]?\d|2[0-3])[:.][0-5]\d)(?!\d|[/.:]\d)")
# Money, with one more figure if it is a range, amounts with commas in the
# thousands, and the numbers of a standard or exam ("ISO 27001/9001").
_FIGURE = re.compile(
    r"(?i)[\u00a3$\u20ac\u20a6]\s?\d+(?:[.,]\d+)*(?:" + _RANGE + r"\d{5,6}(?!" + _BETWEEN + r"?\d))?|"
    r"(?<!\d)(?<!\d[.,/" + _DASHES + r"])[1-9]\d{0,2}(?:,\d{3})+(?!,?\d)|"
    r"(?<=[" + _DASHES + r"])[1-9]\d{0,2},\d{3}(?!,?\d)|"
    r"\b(?:ISO|IEC|RFC|CVE)(?: standards?)?[ -]?\d{3,5}(?:/\d{3,5})*(?!\d)|"
    # Exam codes have three digits, and "Ms" is a person.
    r"\b(?:AZ|DP|PL|SC|AI|(?-i:MS|ms))[ -]?\d{3}(?:/\d{3})*(?!" + _BETWEEN + r"?\d)")
_YEAR = re.compile(r"(?:19|20)\d\d")
_COMPACT_DATE = re.compile(r"(?:19|20)\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])")
_PIXELS_AFTER = re.compile(r"\s?(?:px|pixels)\b", re.IGNORECASE)
# Only a small "ms" is milliseconds: "91234567 Ms Doe" is somebody's number.
_COUNT_AFTER = re.compile(r"\s?(?:ms|(?i:words?|char(?:acter)?s|keywords|jobs|people|users|scans))\b")
_HOLE = "\ue000"  # stands in for a phone number's characters; not a letter, digit or space
_KEYCAP = re.compile("(?<=\\d)\ufe0f?\u20e3")  # the box round a digit typed as an emoji
_REMOVED = "[removed]"

_redis = None


def init(redis_client):
    """Initialise with the app's Redis client."""
    global _redis
    _redis = redis_client


def _is_letter(ch):
    """A letter, digit or combining mark in any script (not "_")."""
    return ch.isalnum() or unicodedata.category(ch)[0] == "M"


def _is_domain(run):
    domain = run.strip(".-")
    parts = domain.split(".")
    if len(parts) < 2 or not all(parts):
        return False
    top = parts[-1]
    is_punycode = top.lower().startswith("xn--")
    if not is_punycode and not (2 <= len(top) <= 24 and not any(ch.isdigit() or ch == "-" for ch in top)):
        return False  # 3.11, v2.0, e.g
    return not (top.lower() == "js" or domain.lower() in _TECH_NAMES)  # Node.js, ASP.NET


def _link_span(word):
    """Where the email or web address in a word starts and ends, or None."""
    if "@" in word or "://" in word or word.lower().startswith("www."):
        return 0, len(word)
    # Runs of letters, digits, marks, "." and "-". The first run that is a
    # domain removes it and the rest of the word, so a path
    # (linkedin.com/in/jane) or a tail (janedoe.dev_thanks) goes too. Closing
    # punctuation at the end of the word is kept.
    start = None
    for i in range(len(word) + 1):
        inside = i < len(word) and (word[i] in ".-" or _is_letter(word[i]))
        if inside and start is None:
            start = i
        elif not inside and start is not None:
            run = word[start:i]
            if _is_domain(run):
                lead = len(run) - len(run.lstrip(".-"))
                end = len(word)
                while end > i and not _is_letter(word[end - 1]) and word[end - 1] not in "/_":
                    end -= 1
                return start + lead, end
            start = None
    return None


def _link_spans(text):
    spans, at = [], 0
    for word in text.split(" "):
        found = _link_span(word)
        if found:
            spans.append((at + found[0], at + found[1]))
        at += len(word) + 1
    return spans


def _is_ordinary(digits):
    """True if every group reads as a score, a year or a round figure."""
    def ordinary(group):
        round_to = 50 if len(group) <= 5 else 1000 if len(group) == 6 else 10000
        return len(group) <= 2 or _YEAR.fullmatch(group) or _COMPACT_DATE.fullmatch(group) or int(group) % round_to == 0
    return all(ordinary(group) for group in re.findall(r"\d+", digits))


def _phone_spans(text):
    """Where the phone numbers are. Every pattern reads the text as typed."""
    # One character for one throughout, so the positions stay the same.
    plain = "".join(str(unicodedata.decimal(ch)) if ch.isdecimal() else ch for ch in text)
    no_dates = _DATE.sub(lambda match: "x" * len(match.group()), plain)
    figures = _FIGURE.sub(lambda match: "x" * len(match.group()), no_dates)
    spans = [match.span() for match in _PHONE.finditer(plain)]
    spans += [match.span() for match in _DIALLED.finditer(no_dates)]
    # Again with dates left in, for a number with a date-like part ("0770 - 09.00 - 123").
    spans += [match.span() for match in _DIALLED.finditer(plain) if no_dates[match.start()] != "x"]
    for pattern in (_LONG, _EIGHT):
        for match in pattern.finditer(figures):
            is_count = " " not in match.group().strip() and _COUNT_AFTER.match(figures, match.end())
            if not (is_count or _is_ordinary(match.group()) or _PIXELS_AFTER.match(figures, match.end())):
                spans.append(match.span())
    for match in _AFTER_PHONE_WORD.finditer(figures):
        groups = re.findall(r"\d+", match.group("n"))
        # Pairs are scores in a list ("62,75,81,90") but a number otherwise ("91 23 45 67").
        in_pairs = "," not in match.group("n") and all(len(group) == 2 for group in groups)
        if (len(groups) == 1 or in_pairs or not _is_ordinary(match.group("n"))) and not _PIXELS_AFTER.match(figures, match.end()):
            spans.append(match.span("n"))

    return spans


def _remove_contact_details(text):
    """Links and phone numbers are each looked for in the text as typed, and all
    that either finds is removed."""
    phones = _phone_spans(text)
    # And links once more with the numbers blanked out: "janedoe.dev.07700 900123".
    holes = list(text)
    for start, end in phones:
        holes[start:end] = _HOLE * (end - start)
    spans = phones + _link_spans(text) + _link_spans("".join(holes))

    out, done = [], 0
    for start, end in sorted(spans):
        if start > done or not out:
            out += [text[done:start], _REMOVED]
        done = max(done, end)
    return "".join(out) + text[done:]


def clean_comment(text):
    """Return a storable comment: one line, most contact details removed, capped."""
    if not isinstance(text, str):
        return ""
    # Fold look-alikes (full-width "ｃｏｍ", "＠", "jane。dev") into plain
    # characters first. NFKC can lengthen text ("㏂" becomes "a.m."), so the
    # cap is applied on both sides of it.
    cap = MAX_COMMENT_CHARS * 4
    text = unicodedata.normalize("NFKC", text[:cap])[:cap].translate(_DOTS)
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    text = _KEYCAP.sub("", text)
    text = _remove_contact_details(" ".join(text.split()))
    return text[:MAX_COMMENT_CHARS].strip()


def save_comment(useful, comment, may_quote=False):
    """Store one comment. Returns True if stored. Never raises."""
    try:
        cleaned = clean_comment(comment)
        if not _redis or not cleaned:
            return False
        date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        key = _PREFIX + date_str
        if _redis.llen(key) >= MAX_COMMENTS_PER_DAY:
            return False
        entry = {
            "date": date_str,
            "useful": bool(useful),
            "comment": cleaned,
            # Permission to quote is only asked for after a Yes.
            "may_quote": bool(useful) and may_quote is True,
        }
        # The comment and its end date go in one step.
        pipe = _redis.pipeline(transaction=True)
        pipe.rpush(key, json.dumps(entry))
        pipe.expire(key, _TTL)
        pipe.execute()
        return True
    except Exception:
        return False


def get_recent(days=30):
    """Return stored comments for the last N days, newest day first."""
    comments = []
    try:
        if not _redis:
            return comments
        today = datetime.now(timezone.utc).date()
        for i in range(max(1, min(int(days), 90))):
            key = _PREFIX + (today - timedelta(days=i)).isoformat()
            for raw in _redis.lrange(key, 0, -1):
                try:
                    if isinstance(raw, bytes):
                        raw = raw.decode()
                    comments.append(json.loads(raw))
                except (ValueError, UnicodeDecodeError):
                    continue
    except Exception:
        pass
    return comments
