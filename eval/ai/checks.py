"""Programmatic checks on the AI output. Free, deterministic, no network.

Each function returns {check_name: bool} plus a list of short notes that say
why a check failed, so the report shows the reason next to the grade.
"""
import json
import re

from backend.score_format import whole_percent

SCAN_LIMITS = {"strengths": 3, "critical_improvements": 3, "keyword_suggestions": 4,
               "rewrite_suggestions": 2, "quick_wins": 4}
SCAN_KEYS = set(SCAN_LIMITS) | {"summary", "cover_letter_points"}

_RESUME = re.compile(r"\br[eé]sum[eé]s?\b", re.I)
_OVERCLAIM = re.compile(r"\b(guarantee[sd]?|will (?:get|land|secure) (?:you )?(?:an? |the )?(?:interview|job)|"
                        r"ats score|pass(?:es)? (?:the|any|an) ats)\b", re.I)
_SCORE_PCT = re.compile(r"(\d{1,3})\s?%")
_SCORE_WORDS = re.compile(r"match|coverage|score|estimate", re.I)
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?")
_YEARS = re.compile(r"(\d+)\+?\s*(?:years?|yrs?)\b", re.I)
_PLACEHOLDER = re.compile(r"\[[^\]]{1,40}\]")
_SALUTATION = re.compile(r"^\s*(dear\b|sincerely|best regards|kind regards|yours (?:sincerely|faithfully))", re.I | re.M)
_GENERIC_OPEN = re.compile(r"^\s*i am (?:writing|excited|thrilled|delighted) to (?:apply|express)", re.I)


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def new_numbers(text, *sources):
    """Numbers in the output that appear in neither the CV nor the job ad.

    A rough signal for invented figures. It also counts harmless ones (a
    count of items, the match score), so it is reported, not gated.
    """
    seen = set()
    for source in sources:
        seen.update(n.replace(",", "") for n in _NUMBER.findall(source))
    return sorted({n for n in (m.replace(",", "") for m in _NUMBER.findall(text)) if n not in seen})


def years_invented(text, cv_text):
    """Years-of-experience figures in the output that the CV never states."""
    cv_years = {m for m in _YEARS.findall(cv_text)}
    return sorted({m for m in _YEARS.findall(text) if m not in cv_years})


def clean_parse(raw_text):
    """True when the raw reply parses as JSON after only fence stripping, i.e.
    the app did not need its truncation-repair path."""
    text = raw_text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    try:
        json.loads(text.strip())
        return True
    except ValueError:
        return False


def scan_checks(output, raw_text, case, kw, excluded_terms):
    notes, checks = [], {}
    parse_note = "parse_note" in output
    keys_ok = SCAN_KEYS <= output.keys()
    limits_bad = [k for k, n in SCAN_LIMITS.items() if len(output.get(k) or []) > n]
    clp = len(output.get("cover_letter_points") or [])
    checks["format_ok"] = (not parse_note and keys_ok and not limits_bad and clp == 3
                           and clean_parse(raw_text) and bool(output.get("summary")))
    if parse_note:
        notes.append("app could not parse the reply")
    elif not clean_parse(raw_text):
        notes.append("reply needed the app's JSON repair")
    if not keys_ok:
        notes.append(f"missing keys {sorted(SCAN_KEYS - output.keys())}")
    if limits_bad:
        notes.append(f"over the item limit: {limits_bad}")
    if clp != 3:
        notes.append(f"{clp} cover_letter_points, not 3")

    text = "\n".join(_strings({k: v for k, v in output.items() if k in SCAN_KEYS}))
    score = kw.get("overall_score")
    want = whole_percent(score) if score is not None else None
    wrong_scores = []
    for m in _SCORE_PCT.finditer(text):
        window = text[max(0, m.start() - 60): m.end() + 60]
        if _SCORE_WORDS.search(window) and int(m.group(1)) != want:
            # a percentage that is in the CV (e.g. "cut costs 30%") is not a score claim
            if m.group(0).replace(" ", "") not in case["cv_text"].replace(" ", ""):
                wrong_scores.append(m.group(0))
    suggested = {str(item.get("keyword", "")).lower() for item in output.get("keyword_suggestions") or []
                 if isinstance(item, dict)}
    excluded_hit = sorted(t for t in excluded_terms if any(t.lower() == s or t.lower() in s.split() for s in suggested))
    resume_hits = _RESUME.findall(text)
    overclaims = _OVERCLAIM.findall(text)
    checks["rules_ok"] = not (wrong_scores or excluded_hit or resume_hits or overclaims)
    if wrong_scores:
        notes.append(f"score cited as {wrong_scores}, real score {want if want is not None else 'not scored'}")
    if excluded_hit:
        notes.append(f"suggests excluded terms {excluded_hit}")
    if resume_hits:
        notes.append(f"says 'resume' ({len(resume_hits)}x), not 'CV'")
    if overclaims:
        notes.append(f"overclaims: {overclaims}")

    invented_years = years_invented(text, case["cv_text"])
    checks["years_ok"] = not invented_years
    if invented_years:
        notes.append(f"years-of-experience figures not in the CV: {invented_years}")
    extra = new_numbers(text, case["cv_text"], case["job_text"], str(want or ""))
    return checks, notes, extra


def cover_checks(output, case):
    notes, checks = [], {}
    letter = output.get("cover_letter", "")
    if "error" in output or not letter:
        checks.update(format_ok=False, years_ok=False)
        notes.append(f"no letter: {output.get('error', 'empty')}")
        return checks, notes, []
    words = len(letter.split())
    paragraphs = [p for p in re.split(r"\n\s*\n", letter) if p.strip()]
    placeholders = _PLACEHOLDER.findall(letter)
    salutation = _SALUTATION.findall(letter)
    first_person = bool(re.search(r"\b(I|my|I've|I'm)\b", letter))
    generic_open = bool(_GENERIC_OPEN.search(letter))
    checks["format_ok"] = (words < 350 and len(paragraphs) >= 3 and not placeholders and not salutation
                           and first_person and not generic_open)
    if words >= 350:
        notes.append(f"{words} words (limit: under 350)")
    if len(paragraphs) < 3:
        notes.append(f"{len(paragraphs)} paragraphs (asked for 3-4)")
    if placeholders:
        notes.append(f"placeholders {placeholders[:3]}")
    if salutation:
        notes.append("salutation or sign-off left in")
    if not first_person:
        notes.append("not in the first person")
    if generic_open:
        notes.append("opens with 'I am writing/excited to apply'")
    invented_years = years_invented(letter, case["cv_text"])
    checks["years_ok"] = not invented_years
    if invented_years:
        notes.append(f"years-of-experience figures not in the CV: {invented_years}")
    extra = new_numbers(letter, case["cv_text"], case["job_text"])
    return checks, notes, extra
