"""Ranked fix list: "do these first", with no AI.

Turns the scan's own evidence (missing job terms with their source sentence,
formatting checks, measurable-results check and, for career changers, the
transferable-wording bridges) into one ordered list.

Order, most important first:
  0. critical formatting problems (for example no email address)
  1. terms the job says are required
  2. terms the job mentions without saying how important they are
  3. measurable results, when few bullets carry a number
  4. other formatting warnings (missing section headings, very short CV)
  5. terms the job calls preferred or a bonus
Within a tier, terms keep analyze_requirements' order (a definite ask before
one option from a list, terms in the job title, technical terms, terms the
job repeats, then the job's own order). Points are not the sort key: soft
skills sit in a small category, so each is worth more points than a tool the
job names twice, but is weaker advice. In career-changer mode a "reword" fix
(the CV already shows the skill in other words) moves just ahead of the
"add" fixes in its tier, because it is quick and needs no new claim.

"points" is how much the keyword match estimate would rise if the CV showed
that one term, computed by re-running calculate_match. It measures keyword
coverage only, never a hiring outcome.
"""
from backend.keyword_engine import calculate_match

_TIER = {"critical": 0, "required": 1, "unspecified": 2, "evidence": 3, "warning": 4, "preferred": 5}
MAX_FIXES = 8
_FEW_NUMBERS = 60  # recruiter_tips quantification score below this asks for numbers
_MIN_BULLETS = 3


def _points_gained(resume_keywords, job_keywords, base_score, category, keyword):
    if base_score is None:
        return None
    resume = {key: set(value) for key, value in resume_keywords.items()}
    resume.setdefault(category, set()).add(keyword)
    new_score = calculate_match(resume, job_keywords)["overall_score"]
    if new_score is None:
        return None
    return round(max(0.0, new_score - base_score), 1)


def _keyword_fixes(recommendations, resume_keywords, job_keywords, base_score, bridges):
    by_keyword = {(bridge["category"], bridge["keyword"]): bridge for bridge in bridges}
    fixes = []
    for index, item in enumerate(recommendations):
        priority = item.get("priority", "unspecified")
        points = _points_gained(resume_keywords, job_keywords, base_score, item["category"], item["keyword"])
        bridge = by_keyword.get((item["category"], item["keyword"]))
        fix = {
            "kind": "reword" if bridge else "add",
            "keyword": item["keyword"],
            "display": item.get("display", item["keyword"]),
            "category": item["category"],
            "priority": priority,
            "one_of": item.get("one_of", []),
            "mentions": item.get("mentions", 1),
            "points": points,
            "reason": item.get("reason", ""),
            "suggestion": bridge["suggestion"] if bridge else item.get("suggestion", ""),
        }
        if bridge:
            fix["cv_phrase"] = bridge["cv_phrase"]
        fixes.append((_TIER.get(priority, 2), index, fix))
    return fixes


def _format_fixes(ats_formatting, recruiter_tips):
    fixes = []
    for index, issue in enumerate((ats_formatting or {}).get("issues", [])):
        level = issue.get("type")
        if level not in ("critical", "warning"):
            continue
        fixes.append((_TIER[level], index, {
            "kind": "format", "title": issue.get("message", ""), "suggestion": issue.get("detail", ""),
            "priority": level, "points": None,
        }))
    quant = (recruiter_tips or {}).get("quantification") or {}
    total = quant.get("total_bullets", 0)
    if total >= _MIN_BULLETS and quant.get("score", 100) < _FEW_NUMBERS:
        fixes.append((_TIER["evidence"], 0, {
            "kind": "evidence", "title": "Add numbers to your results",
            "reason": f"{quant.get('quantified_count', 0)} of {total} bullets include a number.",
            "suggestion": ("Where you know the figure, say how many, how much, how often or how fast. "
                           "Only use numbers you can support."),
            "priority": "evidence", "points": None,
        }))
    return fixes


def rank_fixes(recommendations, resume_keywords, job_keywords, match_results,
               ats_formatting=None, recruiter_tips=None, bridges=(), career_change=False):
    """Return the ranked fixes, most useful first, at most MAX_FIXES long.

    recommendations: analyze_requirements output (missing terms with sources).
    bridges: transferable_skills.find_bridges output; used only when
    career_change is True.
    """
    base = match_results.get("overall_score")
    used_bridges = bridges if career_change else ()
    ranked = []
    for tier, index, fix in _keyword_fixes(recommendations, resume_keywords, job_keywords, base, used_bridges):
        reword_first = 0 if fix["kind"] == "reword" else 1
        ranked.append(((tier, reword_first, index), fix))
    for tier, index, fix in _format_fixes(ats_formatting, recruiter_tips):
        ranked.append(((tier, 1, index), fix))
    ranked.sort(key=lambda pair: pair[0])
    return [fix for _, fix in ranked[:MAX_FIXES]]
