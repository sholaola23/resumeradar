"""
AI-Powered Analysis Module
Uses Claude API for intelligent, contextual resume suggestions.
This is the "smart" part of our hybrid approach.
"""

import os
import re
import json
from anthropic import Anthropic

from backend import ai_cache
from backend import log_safe
from backend.keyword_engine import display_keyword
from backend import ai_budget
from backend import ai_metrics
from backend import ai_ratelimit
from backend import ai_claims
from backend import ai_input
from backend import ai_reply
from backend.ai_reply import OPTIONAL, REQUIRED
from backend.score_format import whole_percent

# Both gates run Sonnet 5 — cheaper AND stronger than Sonnet 4.6
# ($2/$10 vs $3/$15 per MTok). Free scans degrade in tiers as the daily
# cost budget fills: Sonnet 5 → Haiku 4.5 past FREE_ECONOMY_THRESHOLD →
# rule-based suggestions at the hard cap (no AI spend past the cap).
MODEL_FREE = "claude-sonnet-5"
MODEL_FREE_ECONOMY = "claude-haiku-4-5-20251001"
MODEL_PAID = "claude-sonnet-5"

# Past this fraction of the daily cost budget, free scans switch to the
# economy model. Paid tools keep MODEL_PAID until the hard cap.
FREE_ECONOMY_THRESHOLD = 0.60

# Sonnet 5 defaults to adaptive thinking; these are short structured calls,
# so keep thinking off for deterministic cost and latency. Passed via
# extra_body because the pinned SDK (0.43) predates the thinking param.
NO_THINKING = {"thinking": {"type": "disabled"}}

# Cache name for scan suggestions. Change the suffix whenever the scan prompt
# changes, so answers written for the old prompt are not reused. The prompt
# includes analyze_requirements output (priorities, excluded terms) from
# keyword_engine, so a change there needs a new suffix too.
# v2: trustworthy score (PR 90); v3: "not required" terms left out; v4: prompt items kept short
# v5: only checked replies are stored (#143), so a badly shaped v4 answer is never reused
# v6: Claude is told when the CV or job description was cut short (#192)
SCAN_CACHE_TOOL = "scan_suggestions:v6"
# The same for cover letters. v2: the letter is checked and says what was left out.
# v3: Claude is told when the CV or job description was cut short (#192)
LETTER_CACHE_TOOL = "cover_letter:v3"
# Set on a writing tool's result when it came from the 1-hour cache, so the
# route can hand back the visitor's daily go (no Claude call was made). The
# route removes it before replying.
FROM_CACHE = "_from_cache"
# Set on a writing tool's error when Claude answered but nothing was usable.
# The call was paid for, so the route keeps the visitor's daily go; otherwise
# a job description that provokes such replies would get past the daily limit.
BILLED = "_billed"

# The shape each scan field must have before it is cached, signed or shown.
_SCAN_SCHEMA = {
    "summary": REQUIRED,
    "strengths": [REQUIRED],
    "critical_improvements": [{"section": REQUIRED, "issue": REQUIRED, "suggestion": REQUIRED, "priority": OPTIONAL}],
    "keyword_suggestions": [{"keyword": REQUIRED, "where_to_add": REQUIRED, "how_to_add": REQUIRED}],
    "rewrite_suggestions": [{"section": REQUIRED, "current_issue": REQUIRED, "suggested_approach": REQUIRED}],
    "quick_wins": [REQUIRED],
    "cover_letter_points": [REQUIRED],
}
# critical_improvements and rewrite_suggestions hold the same two things under
# different names, so an entry that uses the other list's name still counts (#198).
_SCAN_ALSO = {"issue": "current_issue", "current_issue": "issue",
              "suggestion": "suggested_approach", "suggested_approach": "suggestion"}
_SCAN_KEYS = set(_SCAN_SCHEMA)
# The lists shown as AI advice. The summary and cover letter points also have
# rule-based versions, which carry no AI label.
_ADVICE_LISTS = ("strengths", "critical_improvements", "keyword_suggestions", "rewrite_suggestions", "quick_wins")
# What the note on the results page calls each part.
_PART_NAMES = {
    "summary": "summary",
    "strengths": "strengths",
    "critical_improvements": "key improvements",
    "keyword_suggestions": "how to add keywords",
    "rewrite_suggestions": "section rewrites",
    "quick_wins": "improvements to start with",
    "cover_letter_points": "cover letter points",
}
# The same when some of a list was kept. Any other is "some of the" and its name.
_SOME_OF = {"keyword_suggestions": "some of the advice on how to add keywords"}
# The clinic page shows only these.
_CLINIC_PART_NAMES = {"summary": "summary", "critical_improvements": "key improvements", "quick_wins": "quick wins"}


def _scan_cache_inputs(resume_text, job_description):
    """Cache inputs for scan suggestions.

    The shared cache lower-cases and collapses spacing, which suits the writing
    tools but would hand back stale advice after a capitalisation-only edit
    ("cdn" to "CDN"). Hashing the exact text first keeps those edits distinct.
    The month is included because the prompt states today's date.
    """
    import hashlib
    from datetime import datetime
    exact = lambda text: hashlib.sha256((text or "").encode("utf-8")).hexdigest()
    return exact(resume_text), exact(job_description), datetime.now().strftime("%Y-%m")


def make_client(api_key):
    """Shared Anthropic client. 60s timeout so a hung call fails fast instead
    of riding the SDK's ~10-min default into gunicorn's 120s worker kill.
    No automatic retries: each retry would be another billed request that
    ai_budget.billed_create did not reserve for."""
    return Anthropic(api_key=api_key, timeout=60.0, max_retries=0)


def _recommendation_context(results):
    missing = results.get('missing_keywords', {})
    if 'priority_recommendations' not in results:
        return missing, []
    allowed = {(item['category'], item['keyword']) for item in results['priority_recommendations']}
    filtered = {category: [word for word in words if (category, word) in allowed]
                for category, words in missing.items() if category != 'action_verbs'}
    excluded = sorted({word for category, words in missing.items() if category != 'action_verbs'
                       for word in words if (category, word) not in allowed})
    return filtered, excluded


# Every part of the scan prompt has a length limit, so its cost has one too.
_PROMPT_ITEM_CHARS = 300
_PROMPT_OPTIONS = 10
_PROMPT_EXCLUDED_TERMS = 60
_PROMPT_UNREAD_TERMS = 30


def _clip_around(text, term):
    """At most _PROMPT_ITEM_CHARS of text, keeping the part that names term."""
    if len(text) <= _PROMPT_ITEM_CHARS:
        return text
    found = max(text.lower().find((term or "").lower()), 0)
    start = min(max(found - _PROMPT_ITEM_CHARS // 2, 0), len(text) - _PROMPT_ITEM_CHARS)
    clipped = text[start:start + _PROMPT_ITEM_CHARS]
    return ("…" if start else "") + clipped + ("…" if start + _PROMPT_ITEM_CHARS < len(text) else "")


def _prompt_priorities(priorities):
    """The top priorities for the prompt, each kept short. The report shows
    them in full. Items of ordinary length are unchanged."""
    return [{**item,
             "reason": _clip_around(item["reason"], item["keyword"]),
             "suggestion": _clip_around(item["suggestion"], item["display"]),
             "one_of": item["one_of"][:_PROMPT_OPTIONS]}
            for item in priorities[:8]]


# "2021 (dash) 2023" or "2021 (dash) Mar 2023", but not "in 2023 (dash) 3 months early".
_YEARS_DASH = re.compile(r"(?<=\b(?:19|20)\d\d)[ \t]*\u2014[ \t]*(?=(?:[A-Z][a-z]{2,8} )?(?:19|20)\d\d\b|(?:present|now|current|today)\b)",
                         re.IGNORECASE)


def _no_em_dashes(value):
    """An AI reply with each em dash made a comma, or "to" between years."""
    if isinstance(value, dict):
        return {key: _no_em_dashes(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_no_em_dashes(item) for item in value]
    if not isinstance(value, str):
        return value
    value = _YEARS_DASH.sub(" to ", value)
    value = re.sub(r"^[ \t]*\u2014[ \t]*|[ \t]*\u2014[ \t]*$", "", value, flags=re.MULTILINE)
    value = re.sub(r"(?<=[,.;:!?])[ \t]*\u2014[ \t]*", " ", value)
    return re.sub(r"[ \t]*\u2014[ \t]*", ", ", value)


def _found_in_unread_cv(unread, keyword_results):
    """A prompt line naming the job's terms that our keyword check found only
    in the part of the CV Claude was not sent."""
    if not unread.cut:
        return ""
    matched = keyword_results.get("matched_keywords") or {}
    terms = [display_keyword(term) for term in sorted(
        {term for kind in ("technical_skills", "soft_skills", "certifications", "education")
         for term in matched.get(kind) or [] if unread.has(kind, term)})]
    if not terms:
        return ""
    return (f"\nALREADY IN THE CV, in the part you have not been sent: {', '.join(ai_input.first(terms, _PROMPT_UNREAD_TERMS))}. "
            "Do not call these missing or suggest adding them.")


def _claims(item):
    """The texts of one piece of advice, each checked alone so that words from
    two fields can't read as one name. "Education" and "None listed" also need
    reading together."""
    if not isinstance(item, dict):
        return [item]
    section, *rest = item.values()
    return [text for value in rest for text in (value, f"{section}: {value}")]


def _drop_untrue_advice(found, unread):
    """Take out advice that calls something missing when it is in the part of
    the CV Claude was not sent. Returns the fields left with nothing."""
    if not unread.cut:
        return []
    had = [field for field in found if found[field]]
    found["summary"] = ai_claims.without(found["summary"] or "", unread.contradicts)[0]
    # This list is by definition of missing keywords.
    found["keyword_suggestions"] = [item for item in found["keyword_suggestions"] or []
                                    if not unread.names(item["keyword"]) and not unread.contradicts(item["how_to_add"])]
    for field, items in found.items():
        if isinstance(items, list) and field != "keyword_suggestions":
            found[field] = [item for item in items if not any(map(unread.contradicts, _claims(item)))]
    return [field for field in had if not found[field]]


def _scan_limit_note():
    """Shown on the results page when a visitor is past the daily scan limit."""
    return (f"AI suggestions cover {ai_ratelimit.DAILY_LIMITS['scan']} scans a day from one internet connection, "
            "which everyone on the same network shares. Today's have been used, so this report has no AI rewrite "
            "advice. Everything else in this report works without AI and is complete. "
            "Scan again tomorrow if you want AI advice too.")


def _partial_note(missing, part_names, unread, found):
    """Shown on the results page when part of the AI reply could not be used,
    or Claude was not sent all of the text (unread says what). Empty when the
    page never shows the parts that are missing. found: what was kept."""
    names = [_SOME_OF.get(field, f"some of the {part_names[field]}") if isinstance(found[field], list) and found[field]
             else part_names[field] for field in missing if field in part_names]
    if not names:
        return unread
    parts = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    rest = unread or "Everything else in this report is complete."
    return f"Some of the AI advice for this scan did not come through: {parts}. {rest} For the full advice, scan your CV again."


def _scan_suggestions(message, keyword_results, clinic, sent, unread_cv):
    """(suggestions, whole) from Claude's reply to a scan. Always a full set
    of fields in the right shape. Without any usable advice list the visitor
    gets the rule-based suggestions, and whole is False. sent: the
    ai_input.PromptText Claude was given. unread_cv: what it was not."""
    problems = []
    found, missing = ai_reply.read_json(message, _SCAN_SCHEMA, also=_SCAN_ALSO, problems=problems)
    found = _no_em_dashes(found)
    had_advice = any(found[field] for field in _ADVICE_LISTS)
    emptied = _drop_untrue_advice(found, unread_cv)
    has_advice = any(found[field] for field in _ADVICE_LISTS)
    unread = sent.note("The keyword results cover all of it.")
    suggestions = _get_fallback_suggestions(keyword_results)
    for field in ("summary", "cover_letter_points"):
        # The rule-based report has no place for the note on what was not read.
        if found[field] and (has_advice or not unread):
            suggestions[field] = found[field]
    # Field names are ours. The reply is written from the user's CV, so
    # its text must never reach the logs.
    details = ", ".join(dict.fromkeys(problems))
    if missing:
        print(f"AI reply could not be parsed in full (missing or cut short: {', '.join(missing)})"
              + (f". Details: {details}" if details else ""))
    elif details:
        print(f"AI reply was read in full. Details: {details}")
    if had_advice and not has_advice:
        # Claude answered, so this is not an outage, and asking again would cost the same.
        suggestions["partial_note"] = ("Your CV is long and the AI did not read all of it. Its advice was about things in "
                                       "the part it had not read, so this report uses our own rules instead.")
        return suggestions, not missing
    if not has_advice:
        suggestions["api_error"] = "AI analysis temporarily unavailable. Showing rule-based suggestions."
        return suggestions, False
    part_names = _CLINIC_PART_NAMES if clinic else _PART_NAMES
    note = _partial_note(missing, part_names, unread, found)
    emptied = [part_names[field] for field in emptied if field in part_names and field in _ADVICE_LISTS]
    if emptied:
        note += f" We left this out because it was about things in the part it had not read: {', '.join(emptied)}."
    if note:
        suggestions["partial_note"] = note
    for field in _ADVICE_LISTS:
        suggestions[field] = found[field] or []
    for item in suggestions["critical_improvements"]:
        priority = item["priority"].lower()
        item["priority"] = priority if priority in ("high", "medium", "low") else "medium"
    suggestions["ai_powered"] = True
    return suggestions, not missing


def get_ai_suggestions(resume_text, job_description, keyword_results, clinic=False, role=None, visitor=None):
    """
    Use Claude API to generate intelligent, personalized resume suggestions.

    Args:
        resume_text: The extracted resume text
        job_description: The job description text
        keyword_results: Results from the keyword matching engine
        clinic: a clinic-mode scan (backend/clinic.py): no cache, and the
            spend comes from the clinic pool, not the public budget
        role: clinic only, the target role the visitor chose (free text)
        visitor: public scans only, app._client_ip(). Each Claude call uses
            one of the visitor's daily goes; past the limit the scan gets
            rule-based suggestions. Clinic mode has its own device limits.

    Returns:
        dict with AI-generated suggestions
    """
    api_key = os.getenv("ANTHROPIC_API_KEY")

    if not api_key or api_key == "your-anthropic-api-key-here":
        return _get_fallback_suggestions(keyword_results)

    # An identical CV and job description within the hour reuses the earlier
    # answer (same 1-hour cache as the writing tools). This is what keeps the
    # one-click example scan from costing an AI call on every click.
    # Clinic mode keeps nothing written from a CV, so it skips the cache.
    cache_inputs = _scan_cache_inputs(resume_text, job_description)
    if not clinic:
        cached = ai_cache.cache_get(SCAN_CACHE_TOOL, *cache_inputs)
        if cached is not None:
            return cached
    budget_pool = ai_budget.CLINIC if clinic else ai_budget.PUBLIC

    use = None
    if visitor and not clinic:
        use = ai_ratelimit.check_and_increment("scan", visitor)
        if not use:
            ai_metrics.record_rate_reject(ai_metrics.TOOL_SCAN)
            fallback = _get_fallback_suggestions(keyword_results)
            fallback["limit_note"] = _scan_limit_note()
            return fallback

    # Free tier degrades in tiers: past FREE_ECONOMY_THRESHOLD of the daily
    # cost budget, drop from Sonnet to the economy model; past the hard cap,
    # billed_create refuses and the scan gets rule-based suggestions.
    scan_model = MODEL_FREE
    if ai_budget.spent_fraction(budget_pool) >= FREE_ECONOMY_THRESHOLD:
        scan_model = MODEL_FREE_ECONOMY
    # Empty for public scans, so their prompt (and cache) are unchanged.
    role_line = f"\nTARGET ROLE: The user is aiming for this kind of role: {role}." if (clinic and role) else ""

    try:
        client = make_client(api_key)

        # Build a focused prompt with the analysis context
        recommendation_missing, excluded_terms = _recommendation_context(keyword_results)
        missing_technical = recommendation_missing.get("technical_skills", [])
        missing_soft = recommendation_missing.get("soft_skills", [])
        missing_certs = recommendation_missing.get("certifications", [])
        # Round to match the UI's score circle display — the AI must cite the
        # exact number the user sees (69.6 in prompt vs "70%" on screen reads
        # as two different scores).
        score_value = keyword_results.get("overall_score")
        match_score = f"{whole_percent(score_value)}%" if score_value is not None else "Not scored: too few recognised job terms"
        priorities = keyword_results.get('priority_recommendations', [])
        score_rule = (f'If you mention the score, call it the "keyword match estimate" and use exactly {match_score}.'
                      if score_value is not None else "Do not state or invent a match percentage. The result is Not scored.")

        from datetime import datetime
        today = datetime.now().strftime('%B %Y')

        sent = ai_input.PromptText()
        cv, job = sent.cv(resume_text, 6000), sent.job(job_description, 3000)
        unread_cv = ai_claims.UnreadCV(sent.cv_read, sent.cv_unread)
        prompt = f"""You are an expert career coach and ATS (Applicant Tracking System) optimization specialist.
Today's date is {today}. Any dates from 2025 or earlier are in the PAST, not the future. Do NOT flag past dates as fake or future-dated.

Analyze this resume against the job description and provide specific, actionable suggestions.

RESUME:
{cv}

JOB DESCRIPTION:
{job}

KEYWORD ANALYSIS RESULTS:
- Keyword match estimate: {match_score}
- Missing Technical Skills: {', '.join(ai_input.first(missing_technical, 15)) if missing_technical else 'None'}
- Missing Soft Skills: {', '.join(ai_input.first(missing_soft, 10)) if missing_soft else 'None'}
- Missing Certifications: {', '.join(ai_input.first(missing_certs, 5)) if missing_certs else 'None'}

SCORE RULE: {score_rule} This is not an employer score or a prediction of suitability, ranking, or interviews. Never infer missing experience from missing wording alone.
PRIORITIZED REQUIREMENTS: {json.dumps(_prompt_priorities(priorities))}
Use these source-grounded priorities instead of alphabetically choosing tools. Respect required versus preferred criteria and alternative tools. Do not recommend a missing alternative when an accepted tool is already demonstrated.
EXCLUDED TERMS: {json.dumps(ai_input.first(excluded_terms, _PROMPT_EXCLUDED_TERMS))}. These are satisfied alternatives or lack actionable requirement evidence. Do not describe them as required gaps anywhere, including the summary, quick wins, or keyword suggestions.
WORDING: Call the document a "CV", not a "resume", and use UK spelling. Never use an em dash. Write tool and product names with their usual capitalisation (CDN, PostgreSQL).
TRUTHFULNESS: Never add skills, metrics, or years of experience. Ask the user to supply real evidence; any suggested claim must be conditional on their actual experience. Do not suggest "seniority framing" to conceal an experience shortfall.{role_line}{sent.cut_short()}{_found_in_unread_cv(unread_cv, keyword_results)}

IMPORTANT: Keep your response concise. Each string value should be 1-2 sentences max. Respond with ONLY valid JSON, no other text:
{{
    "summary": "2-3 sentence overall assessment",
    "strengths": ["Strength 1", "Strength 2", "Strength 3"],
    "critical_improvements": [
        {{
            "section": "Section name",
            "issue": "Brief issue",
            "suggestion": "Brief fix",
            "priority": "high"
        }}
    ],
    "keyword_suggestions": [
        {{
            "keyword": "Missing keyword",
            "where_to_add": "Section name",
            "how_to_add": "Brief example"
        }}
    ],
    "rewrite_suggestions": [
        {{
            "section": "Section name",
            "current_issue": "Brief issue",
            "suggested_approach": "Brief suggestion"
        }}
    ],
    "quick_wins": ["Quick win 1", "Quick win 2", "Quick win 3"],
    "cover_letter_points": [
        "Key point 1: a specific talking point for a cover letter, connecting a resume strength to a job requirement",
        "Key point 2: another angle to highlight in the cover letter",
        "Key point 3: a third compelling point to mention"
    ]
}}

IMPORTANT COACHING FOCUS:
- In quick_wins and rewrite_suggestions, actively coach the user to ADD MEASURABLE IMPACT to their experience bullets. Advise them to think about: numbers, percentages, team sizes, time saved, cost reduced, revenue generated, uptime improved, users served, projects delivered. For example: "Your bullet about CI/CD pipelines would be stronger with a metric: how much did deployment time improve? Add the number."
- Do NOT invent numbers for them. Ask them to recall and add their own real figures.
- Emphasize: recruiters and ATS systems favor bullets with quantified results.

Limit: max 3 strengths, max 3 critical_improvements, max 4 keyword_suggestions, max 2 rewrite_suggestions, max 4 quick_wins, exactly 3 cover_letter_points. Keep each value SHORT. Cover letter points should be specific and actionable, not generic."""

        message = ai_budget.billed_create(
            client,
            model=scan_model,
            max_tokens=3000,
            messages=[
                {"role": "user", "content": prompt}
            ],
            extra_body=NO_THINKING,
            pool=budget_pool,
        )
        if message is None:
            ai_ratelimit.release(use)
            fallback = _get_fallback_suggestions(keyword_results)
            fallback["api_error"] = "AI analysis temporarily unavailable. Showing rule-based suggestions."
            if clinic:
                # The budget refused before sending, so nothing was billed.
                fallback["unbilled"] = True
            return fallback

        suggestions, whole = _scan_suggestions(message, keyword_results, clinic, sent, unread_cv)
        # Only a complete answer is reused; any other is retried next time.
        if whole and not clinic:
            ai_cache.cache_set(SCAN_CACHE_TOOL, suggestions, *cache_inputs)
        return suggestions

    except Exception as e:
        print(f"Claude API error: {log_safe.describe(e)}")
        # A timeout or dropped connection may still be billed, so it keeps the go.
        if ai_budget.turned_away_unbilled(e):
            ai_ratelimit.release(use)

        # Return fallback suggestions if API fails
        fallback = _get_fallback_suggestions(keyword_results)
        fallback["api_error"] = "AI analysis temporarily unavailable. Showing rule-based suggestions."
        return fallback


_SIGN_OFF_START = re.compile(r"(?:yours|sincerely|best regards)\b", re.IGNORECASE)
_SIGN_OFF_WORDS = re.compile(r"\b(?:yours|sincerely|faithfully|truly|respectfully|best regards)\b|\[[^\]]{0,60}\]", re.IGNORECASE)


def _names_only(words):
    """True when no word starts with a small letter, as in "Jordan Example"."""
    return not any(word[0].islower() for word in words)


# Who a greeting names by role, and the small words that join it to a name.
_ROLES = set("all colleagues committee department everyone folks friends hr lead leader madam manager managers member "
             "members panel people recruiter recruiters sir sirs team teams".split())
_GREETING_WORDS = _ROLES | set("a acquisition and at for head hiring of or recruiting recruitment selection talent the".split())
_COMPANY = {"inc", "ltd", "llc", "plc"}
_SHORTENED = _COMPANY | set("mr mrs ms mx dr prof st co corp jr sr".split())


def _greets(words):
    """True when these words, after "Dear", can only be who the letter is to."""
    after_role = False
    for word in words:
        word = word.strip("*_[](),")
        plain = word.rstrip(".").lower()
        known = plain in _GREETING_WORDS
        if word.endswith(".") and len(plain) > 1 and plain not in _SHORTENED:
            return False  # a full stop: the next sentence has started
        if not known and (word[:1].islower() or word[:1].isdigit() or after_role or re.search(r"\w\w\.[A-Z0-9]", word)):
            return False
        after_role = plain in _ROLES or plain in _COMPANY
    return 0 < len(words) <= 12


def _without_greeting(line):
    """The line without the "Dear Hiring Manager," it starts with."""
    start = re.match(r"\s*[*_]*dear\s", line, re.IGNORECASE)
    if not start:
        return line
    for mark in re.finditer(r"[,:!\u2013\u2014]|\s-", line):
        rest = line[mark.end():].strip()
        if "*" in start[0] or "_" in start[0]:
            rest = rest.lstrip("*_ ")
        if mark[0] == "," and rest.split(" ", 1)[0].lower().rstrip(".,") in _COMPANY:
            continue  # "Acme, Inc. Hiring Team,"
        greeted = _greets(line[start.end():mark.start()].split())
        return rest if greeted and not rest[:1].islower() else line
    return "" if _greets(line[start.end():].split()) else line


def _letter_body(text):
    """The letter without its greeting, sign-off and headings. Only those words
    go: a sentence that shares a line with one, or starts like one, is kept."""
    kept = []
    for line in text.split("\n"):
        words = line.split()
        if _SIGN_OFF_START.match(line.strip()):
            names = _SIGN_OFF_WORDS.sub(" ", line).split()
            if len(names) <= 6 and _names_only(names):
                continue
        if words and words[0] in ("#", "##"):
            if len(words) <= 13 and (words[-1][-1] not in ".!?" or "cover letter" in line.lower()):
                continue
            line = line.split(None, 1)[-1]
        rest = _without_greeting(line)
        if rest or not words:
            kept.append(rest)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()


def _failed_call(message, error):
    """The answer when a request to Claude failed. A timeout or dropped
    connection may still be billed, so it keeps the visitor's daily go."""
    return {"error": message} if ai_budget.turned_away_unbilled(error) else {"error": message, BILLED: True}


def generate_cover_letter(resume_text, job_description):
    """
    Generate a tailored cover letter using resume + job description.
    Returns the cover letter text or an error message.

    Integrates: cache lookup → budget check → Claude call → cache store → metrics.
    """
    tool = ai_metrics.TOOL_COVER_LETTER
    ai_metrics.record_request(tool)

    # Check cache first
    cached = ai_cache.cache_get(LETTER_CACHE_TOOL, resume_text, job_description)
    if cached is not None:
        ai_metrics.record_cache_hit(tool)
        cached[FROM_CACHE] = True
        return cached

    api_key = os.getenv("ANTHROPIC_API_KEY")

    if not api_key or api_key == "your-anthropic-api-key-here":
        ai_metrics.record_error(tool)
        return {"error": "AI service not configured. Please try again later."}

    try:
        client = make_client(api_key)

        from datetime import datetime
        now = datetime.now()
        today = f"{now.day} {now:%B %Y}"  # 28 December 2026

        sent = ai_input.PromptText()
        cv, job = sent.cv(resume_text, 6000), sent.job(job_description, 3000)
        no_gaps = ("\nDo not write that the candidate lacks, does not know or is new to anything the job asks for. Leave it out."
                   if sent.cv_unread.strip() else "")
        prompt = f"""You are an expert career coach writing a professional cover letter.

Using the resume and job description below, write a compelling 3-4 paragraph cover letter that:
1. Opens with a specific, engaging hook, NOT "I am writing to apply for..."
2. Connects the candidate's strongest experiences to the job requirements
3. Highlights 2-3 measurable achievements from their resume
4. Closes with enthusiasm and a clear call to action
5. Uses a professional but warm tone

RESUME:
{cv}

JOB DESCRIPTION:
{job}

Today's date: {today}

RULES:
- Do NOT invent experience or skills not present in the resume
- Do NOT state a years-of-experience figure unless the resume explicitly states one, and never derive it from dates or echo the job description's requirement
- Do NOT include placeholder text like [Company Name] or [Your Name]. Use generic "your team" / "this role" if company name isn't in the job description
- Write 250 to 300 words, and never more than 350
- Use UK spelling, and never use an em dash
- Write in first person
- Do NOT include "Dear Hiring Manager" or sign-off, just the body paragraphs
- Make every sentence count, with no filler{sent.cut_short()}{no_gaps}

Write the cover letter body now:"""

        message = ai_budget.billed_create(
            client,
            model=MODEL_PAID,
            max_tokens=1500,
            messages=[
                {"role": "user", "content": prompt}
            ],
            extra_body=NO_THINKING,
        )
        if message is None:
            ai_metrics.record_budget_reject(tool)
            return {"error": ai_budget.BUDGET_EXCEEDED_MESSAGE}

        ai_metrics.record_claude_call(tool)

        cover_letter, whole = ai_reply.read_text(message)

        cover_letter = _no_em_dashes(_letter_body(cover_letter))
        unread_cv = ai_claims.UnreadCV(sent.cv_read, sent.cv_unread)
        cover_letter, taken_out = ai_claims.without(cover_letter, unread_cv.disowns)

        if not cover_letter:
            ai_metrics.record_error(tool)
            return {"error": "Could not generate cover letter. Please try again.", BILLED: True}

        notes = [sent.note("Check the letter against your full CV before you send it, and add anything important it leaves out.")]
        if not whole:
            notes.insert(0, "This draft was cut short, so its ending is missing. Finish it yourself or write a new one.")
        if taken_out:
            notes.append("We took out wording that said you lack something your CV has, so check that the letter still reads well.")
        result = {"cover_letter": cover_letter}
        if any(notes):
            result["note"] = " ".join(filter(None, notes))
        if whole:
            ai_cache.cache_set(LETTER_CACHE_TOOL, result, resume_text, job_description)

        return result

    except Exception as e:
        ai_metrics.record_error(tool)
        print(f"Cover letter generation error: {log_safe.describe(e)}")
        return _failed_call("Could not generate cover letter. Please try again.", e)


def enhance_bullet_point(bullet_text, job_context=None):
    """
    Rewrite a weak bullet point with metrics, action verbs, and impact.

    Integrates: cache lookup → budget check → Claude call → cache store → metrics.
    """
    tool = ai_metrics.TOOL_ENHANCE_BULLET
    ai_metrics.record_request(tool)

    # Check cache first
    cached = ai_cache.cache_get(tool, bullet_text, job_context or "")
    if cached is not None:
        ai_metrics.record_cache_hit(tool)
        cached[FROM_CACHE] = True
        return cached

    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key or api_key == "your-anthropic-api-key-here":
        ai_metrics.record_error(tool)
        return {"error": "AI service not configured."}

    try:
        client = make_client(api_key)

        context_line = f"\nTarget role: {job_context}" if job_context else ""

        prompt = f"""You are a resume writing expert. Rewrite this weak resume bullet point to be stronger.

Original bullet: {bullet_text}{context_line}

Rules:
- Start with a strong action verb
- Add a placeholder for metrics where the candidate should fill in numbers (use [X] or [X%])
- Keep it to 1-2 lines max
- Make it specific and results-oriented
- Do NOT invent specific numbers — use [X], [X%], [X+] as placeholders
- Return ONLY the rewritten bullet point, nothing else

Rewritten bullet:"""

        message = ai_budget.billed_create(
            client,
            model=MODEL_PAID,
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
            extra_body=NO_THINKING,
        )
        if message is None:
            ai_metrics.record_budget_reject(tool)
            return {"error": ai_budget.BUDGET_EXCEEDED_MESSAGE}

        ai_metrics.record_claude_call(tool)

        enhanced, whole = ai_reply.read_text(message)
        if not whole:
            ai_metrics.record_error(tool)
            return {"error": "Could not enhance bullet point. Please try again.", BILLED: True}
        if enhanced.startswith('- '):
            enhanced = enhanced[2:]
        if enhanced.startswith('• '):
            enhanced = enhanced[2:]

        result = {"enhanced": enhanced}
        ai_cache.cache_set(tool, result, bullet_text, job_context or "")

        return result

    except Exception as e:
        ai_metrics.record_error(tool)
        print(f"Bullet enhance error: {log_safe.describe(e)}")
        return _failed_call("Could not enhance bullet point. Please try again.", e)


def generate_resume_summary(resume_text, job_description):
    """
    Generate a professional summary paragraph from resume + job description.

    Integrates: cache lookup → budget check → Claude call → cache store → metrics.
    """
    tool = ai_metrics.TOOL_GENERATE_SUMMARY
    ai_metrics.record_request(tool)

    # Check cache first
    cached = ai_cache.cache_get(tool, resume_text, job_description)
    if cached is not None:
        ai_metrics.record_cache_hit(tool)
        cached[FROM_CACHE] = True
        return cached

    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key or api_key == "your-anthropic-api-key-here":
        ai_metrics.record_error(tool)
        return {"error": "AI service not configured."}

    try:
        client = make_client(api_key)

        sent = ai_input.PromptText()
        prompt = f"""You are a resume writing expert. Write a professional summary paragraph for the top of a resume.

RESUME CONTENT:
{sent.cv(resume_text, 4000)}

TARGET JOB:
{sent.job(job_description, 2000)}

Rules:
- Write 3-4 sentences (50-80 words)
- Start with the candidate's professional identity and years of experience
- Highlight 2-3 key skills that match the job requirements
- End with what they bring to the role
- Use confident, third-person language (no "I")
- Do NOT invent experience not present in the resume
- Do NOT state a years-of-experience figure unless the resume explicitly states one — never derive it from dates or echo the job description's requirement
- Return ONLY the summary paragraph, nothing else

Professional Summary:"""

        message = ai_budget.billed_create(
            client,
            model=MODEL_PAID,
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
            extra_body=NO_THINKING,
        )
        if message is None:
            ai_metrics.record_budget_reject(tool)
            return {"error": ai_budget.BUDGET_EXCEEDED_MESSAGE}

        ai_metrics.record_claude_call(tool)

        summary, whole = ai_reply.read_text(message)
        if not whole:
            ai_metrics.record_error(tool)
            return {"error": "Could not generate summary. Please try again.", BILLED: True}
        result = {"summary": summary}
        if sent.note():
            result["note"] = sent.note()
        ai_cache.cache_set(tool, result, resume_text, job_description)

        return result

    except Exception as e:
        ai_metrics.record_error(tool)
        print(f"Summary generation error: {log_safe.describe(e)}")
        return _failed_call("Could not generate summary. Please try again.", e)


CLINIC_REWRITE_UNAVAILABLE = "The Canva-ready version isn't available right now. Please try again in a few minutes."


_REWRITE_SCHEMA = {
    "summary": REQUIRED,
    "skills": [REQUIRED],
    "experience": [{"heading": OPTIONAL, "bullets": [REQUIRED]}],
    "education": [REQUIRED],
}


_REWRITE_CV_CHARS = 6000  # how much of the CV Claude is sent; more costs more
_MAX_ROLES = 8


def _clip(items, limit, max_chars=400):
    return [item[:max_chars] for item in items or []][:limit]


def _clean_rewrite(data):
    """(sections within bounds, or None if there is nothing to show;
    names of sections cut short by the bounds; headings of jobs left out)."""
    experience = [{"heading": role["heading"][:200], "bullets": _clip(role["bullets"], 6)}
                  for role in data["experience"] or [] if role["heading"] or role["bullets"]]
    out = {
        "summary": (data["summary"] or "")[:1200],
        "skills": _clip(data["skills"], 15, 80),
        "experience": experience[:_MAX_ROLES],
        "education": _clip(data["education"], 6, 300),
    }
    # What every section would hold without the bounds, to see which were cut.
    full = {
        "summary": data["summary"] or "",
        "skills": data["skills"] or [],
        "experience": [role for role in data["experience"] or [] if role["heading"] or role["bullets"]][:_MAX_ROLES],
        "education": data["education"] or [],
    }
    left_out = [role["heading"] or role["bullets"][0] for role in experience[_MAX_ROLES:]]
    return (out if any(out.values()) else None), [name for name in out if out[name] != full[name]], left_out


def _drop_untrue_lines(found, unread):
    """Take lines out of a Canva-ready version that say the CV lacks something
    Claude was not sent, or that stand in for it ("Not stated in the CV").
    Returns the names of sections left with nothing."""
    if not unread.cut:
        return []
    had = [name for name in found if found[name]]
    untrue = lambda text: unread.is_placeholder(text) or unread.contradicts(text)
    found["summary"] = ai_claims.without(found["summary"] or "", untrue)[0]
    for role in found["experience"] or []:
        role["heading"] = "" if unread.is_placeholder(role["heading"]) else role["heading"]
        role["bullets"] = [bullet for bullet in role["bullets"] if not unread.is_placeholder(bullet)]
    found["experience"] = [role for role in found["experience"] or [] if role["heading"] or role["bullets"]]
    for name in ("skills", "education"):
        found[name] = [item for item in found[name] or [] if not untrue(item)]
    return [name for name in had if not found[name]]


def _rewrite_note(missing, trimmed, left_out, sent):
    """What a Canva-ready version leaves out, or "" when it is complete.

    left_out: headings of jobs past the limit. sent: the ai_input.PromptText
    Claude was given.
    """
    notes = []
    names = [name for name in (*_REWRITE_SCHEMA, ai_reply.OTHER) if name in missing or name in trimmed]
    if names:
        # Trying again only helps when Claude's reply was the problem.
        notes.append(f"Part of your CV is missing from this version: {', '.join(names)}. "
                     f"Add it from your own CV{'' if trimmed else ', or try again'}.")
    if left_out:
        notes.append(f"There was no room for: {'; '.join(left_out)}. Add this from your own CV.")
    notes.append(sent.note("Add the rest from your own CV." if "Your CV" in sent.left_out else ""))
    return " ".join(filter(None, notes))


def generate_clinic_rewrite(resume_text, job_description, role=None):
    """
    Clinic mode: a sectioned version of the CV (summary, skills, experience
    bullets, education) to paste into a CV template, aimed at one job.

    Uses only facts in the CV. Counts against the clinic pool, and nothing
    is cached. Returns the sections, or {"error": ...} with "unbilled": True
    only when nothing was sent (no key, or the budget refused).
    """
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key or api_key == "your-anthropic-api-key-here":
        return {"error": CLINIC_REWRITE_UNAVAILABLE, "unbilled": True}

    model = MODEL_FREE
    if ai_budget.spent_fraction(ai_budget.CLINIC) >= FREE_ECONOMY_THRESHOLD:
        model = MODEL_FREE_ECONOMY
    role_line = f"The user is aiming for this kind of role: {role}.\n" if role else ""

    sent = ai_input.PromptText(quote=True)  # never saved or emailed
    cv, job = sent.cv(resume_text, _REWRITE_CV_CHARS), sent.job(job_description, 3000)
    empty_sections = ("\nLeave a list empty when the text above has nothing for it. Never write \"not stated\" or similar."
                      if sent.cv_unread.strip() else "")
    prompt = f"""You are helping a job seeker lay out their CV for one job, so they can paste each section into a CV design template.

CV:
{cv}

JOB ADVERT:
{job}

{role_line}RULES:
- Use ONLY facts that are in the CV. Never add experience, employers, dates, qualifications, skills, tools, numbers or results that the CV does not state.
- Where a bullet would be stronger with a figure the CV does not give, write the bullet without it. Do not make one up.
- Put first the skills and experience that match the job advert, in the advert's wording where the CV supports it.
- Leave out contact details, addresses, dates of birth and ID numbers.
- Use UK spelling and plain, active language. Start each bullet with an action verb.
- Summary: 3 sentences at most. Skills: up to 12 short items. Experience: each role as a heading ("Job title, Organisation, dates" as the CV gives them) with 3 to 5 bullets. Education: one line per qualification.{sent.cut_short()}{empty_sections}

Respond with ONLY valid JSON, no other text:
{{"summary": "...", "skills": ["..."], "experience": [{{"heading": "...", "bullets": ["..."]}}], "education": ["..."]}}"""

    try:
        client = make_client(api_key)
        message = ai_budget.billed_create(
            client,
            model=model,
            max_tokens=2000,
            messages=[{"role": "user", "content": prompt}],
            extra_body=NO_THINKING,
            pool=ai_budget.CLINIC,
        )
        if message is None:
            return {"error": ai_budget.BUDGET_EXCEEDED_MESSAGE, "unbilled": True}
        found, missing = ai_reply.read_json(message, _REWRITE_SCHEMA, exact=True)
        missing += _drop_untrue_lines(found, ai_claims.UnreadCV(sent.cv_read, sent.cv_unread))
        sections, trimmed, left_out = _clean_rewrite(found)
        # Bullets without the job they belong to: the title and employer are lost.
        if "experience" not in missing and any(role["bullets"] and not role["heading"] for role in found["experience"] or []):
            missing.insert(0, "experience")
        if missing:
            print(f"Clinic rewrite could not be parsed in full (missing or cut short: {', '.join(missing)})")
        if sections is None:
            return {"error": CLINIC_REWRITE_UNAVAILABLE}
        note = _rewrite_note(missing, trimmed, left_out, sent)
        return {"sections": sections, "note": note} if note else {"sections": sections}
    except Exception as e:
        print(f"Clinic rewrite error: {log_safe.describe(e)}")
        return {"error": CLINIC_REWRITE_UNAVAILABLE}


def _get_fallback_suggestions(keyword_results):
    """
    Generate rule-based suggestions when AI is unavailable.
    Still useful, just not as personalized.
    """
    suggestions = {
        "summary": "",
        "strengths": [],
        "critical_improvements": [],
        "keyword_suggestions": [],
        "rewrite_suggestions": [],
        "quick_wins": [],
        "cover_letter_points": [],
        "ai_powered": False,
    }

    score = keyword_results.get("overall_score", 0)
    missing_tech = [display_keyword(k) for k in keyword_results.get("missing_keywords", {}).get("technical_skills", [])]
    missing_soft = [display_keyword(k) for k in keyword_results.get("missing_keywords", {}).get("soft_skills", [])]
    missing_certs = [display_keyword(k) for k in keyword_results.get("missing_keywords", {}).get("certifications", [])]

    # Describe coverage, not suitability or interview prospects.
    if score is None:
        suggestions["summary"] = "Not scored: too few recognized job terms for a useful estimate. Review the job requirements manually; writing suggestions are still available."
    else:
        suggestions["summary"] = f"Your custom job-description match estimate is {whole_percent(score)}%. Review the priorities below and describe the experience you can support. Missing wording does not necessarily mean missing experience."

    # Generate keyword suggestions
    for keyword in missing_tech[:5]:
        suggestions["keyword_suggestions"].append({
            "keyword": keyword,
            "where_to_add": "Skills section or relevant experience bullets",
            "how_to_add": f"If you have experience with {keyword}, describe a real project or task where you used it. Otherwise, do not add it as a skill."
        })

    # Generate quick wins
    quick_wins = []
    if missing_tech:
        quick_wins.append(f"If you have used these tools, describe where you used them: {', '.join(missing_tech[:5])}")
    if missing_soft:
        quick_wins.append(f"If supported by your experience, give examples of: {', '.join(missing_soft[:3])}")
    if missing_certs:
        quick_wins.append(f"If you hold any of these certifications, add them prominently: {', '.join(missing_certs[:3])}")
    quick_wins.append("Ensure your CV summary mirrors the language of the job description.")
    quick_wins.append("Start each experience bullet point with a strong action verb (Led, Built, Improved, Designed).")

    priorities = keyword_results.get('priority_recommendations')
    if priorities is not None:
        suggestions['keyword_suggestions'] = [
            {'keyword': item.get('display', item['keyword']), 'where_to_add': 'Relevant experience or qualifications', 'how_to_add': item['suggestion']}
            for item in priorities[:5]
        ]
        quick_wins = [item['suggestion'] for item in priorities[:3]] + [
            "Describe one relevant project and your contribution using only facts you can support.",
            "Keep job titles, dates and qualifications accurate when tailoring your CV.",
        ]
    suggestions["quick_wins"] = quick_wins

    # Generate basic cover letter points from available data
    cl_points = []
    matched_tech = [display_keyword(k) for k in keyword_results.get("matched_keywords", {}).get("technical_skills", [])]
    if matched_tech:
        top_skills = ', '.join(matched_tech[:3])
        cl_points.append(f"Highlight your experience with {top_skills}, which directly aligns with the role's technical requirements.")
    if score is not None and score >= 50:
        cl_points.append("Give a concrete example of your experience with a required skill, explaining your own contribution.")
    else:
        cl_points.append("Explain relevant transferable experience honestly and distinguish it from skills you are still learning.")
    cl_points.append("Open with a specific reason you're drawn to this company or role, beyond just the job title.")
    suggestions["cover_letter_points"] = cl_points[:3]

    return suggestions
