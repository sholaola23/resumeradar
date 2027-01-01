"""Career-changer mode: find CV wording from another field that may show a skill
the job asks for in its own words.

Deterministic, no AI. Used only for advice ("you could describe this in the
job's words"), never for the match estimate: a bridge does not turn a missing
term into a matched one. Plain-word synonyms that should count towards the
score ("worked in a team" for teamwork) belong in the matcher's alias table,
not here.

Each entry maps a recognised job term (from backend/keyword_engine.py's
vocabulary) to patterns for phrases a teacher, nurse, retail worker, carer,
hospitality worker or administrator might use for the same kind of work.
"""
import re

from backend.keyword_engine import _QUALIFICATION_DENIED, NOT_HELD, display_keyword

# term -> regex patterns (case-insensitive) for wording from other fields.
TRANSFERABLE_PHRASES = {
    "stakeholder management": [
        r"liais(?:ed|ing|e) with (?:parents|families|carers|suppliers|landlords|the council|local authorit(?:y|ies)|external agencies)",
        r"managed (?:client|customer|supplier) relationships",
        r"parents['’]? evenings?",
    ],
    "conflict resolution": [
        r"(?:handled|resolved|dealt with|managed) (?:customer |patient |guest )?complaints",
        r"de-?escalat\w+",
        r"resolved disputes",
        r"behaviour management",
    ],
    "project management": [
        r"organised (?:events?|a conference|school trips?|fundraisers?)",
        r"planned and (?:delivered|ran|led)",
        r"event planning",
        r"managed (?:a |the )?(?:refit|store opening|relocation|office move)",
    ],
    "time management": [
        r"managed (?:a |my )?caseload",
        r"(?:planned|managed|wrote) (?:staff |the )?rotas?",
        r"shift planning",
    ],
    "prioritization": [
        r"\btriag(?:e|ed|ing)\b",
        r"prioritis(?:ed|ing|e) (?:patients|tasks|cases|workload|jobs)",
    ],
    "presentation": [
        r"taught (?:classes|lessons|groups|students|pupils)",
        r"delivered (?:training|workshops|lessons|assemblies)",
        r"led assemblies",
    ],
    "communication": [
        r"explained (?:care plans|treatment|procedures|products|policies)",
        r"wrote (?:reports|care notes|incident reports|handover notes)",
        r"(?:gave|led) handovers?",
    ],
    "mentoring": [
        r"trained (?:new )?(?:staff|starters|colleagues|team members|volunteers|apprentices)",
        r"supervised (?:trainees|students on placement|student nurses|apprentices)",
        r"\bonboarded (?:new )?(?:staff|starters|colleagues)",
        r"\bmentor(?:ed|ing)? (?:newly qualified|new) (?:teachers|staff|nurses)",
    ],
    "leadership": [
        r"\bshift (?:lead|leader|supervisor|manager)\b",
        r"\bhead of (?:department|year|house)\b",
        r"supervised (?:a team|staff|the team|\d+ staff)",
        r"\bward manager\b|\bstore manager\b|\bduty manager\b",
    ],
    "customer facing": [
        r"front of house",
        r"served customers",
        r"(?:front desk|reception) (?:duties|role|work)",
        r"(?:patient|guest|customer)[- ]facing",
    ],
    "analytical": [
        r"(?:tracked|reviewed|used) (?:pupil |student |assessment |sales |stock )?(?:progress |performance )?data",
        r"stock (?:control|reconciliation|takes?)",
        r"\breconcil(?:ed|ing|iations?)\b",
    ],
    "attention to detail": [
        r"medication administration|administered medication",
        r"(?:accurate|kept) (?:records|care notes|patient records)",
        r"cash handling|cashing up",
    ],
    "cross-functional": [
        r"multi-?disciplinary (?:team|teams|working)",
        r"\bMDT\b",
        r"worked (?:with|across) (?:other )?departments",
    ],
    "relationship building": [
        r"built (?:strong )?(?:rapport|relationships)",
        r"repeat customers|regular customers",
    ],
    "adaptability": [
        r"covered (?:different|multiple|other) (?:roles|departments|wards|classes)",
        r"worked across (?:wards|departments|sites|year groups)",
    ],
    "decision making": [
        r"clinical judgement",
        r"made decisions under pressure",
    ],
    "quality assurance": [
        r"quality checks",
        r"(?:ran|carried out|completed) (?:internal )?audits",
        r"\binspections?\b",
    ],
    "compliance": [
        r"health and safety",
        r"\bsafeguarding\b",
        r"food (?:hygiene|safety)",
        r"\bCOSHH\b",
    ],
}

_COMPILED = {term: [re.compile(pattern, re.IGNORECASE) for pattern in patterns]
             for term, patterns in TRANSFERABLE_PHRASES.items()}

_MAX_PHRASE = 60


def _missing_terms(match_results, recommendations=None):
    asked = None if recommendations is None else {(item["category"], item["keyword"]) for item in recommendations}
    for category, keywords in match_results.get("missing_keywords", {}).items():
        if category == "action_verbs":
            continue
        for keyword in keywords:
            if asked is None or (category, keyword) in asked:
                yield category, keyword


# "No experience of triage yet", "never handled complaints": a denial at most
# three words before the phrase, with no punctuation between, means it is not
# evidence. "Never missed a shift and handled complaints" is still evidence.
_DENIAL_BEFORE = re.compile(
    r"\b(?:no|not|never|without|lack(?:s|ed|ing)?|cannot|(?:haven|hasn|don|doesn|didn|wasn|weren|can|couldn)['’]t)"
    r"\s+(?:[\w'’-]+\s+){0,2}$", re.IGNORECASE)


# "Health and safety: none", "Health and safety and COSHH – no experience". In a comma
# list, only the short list of denials covers every name in it, as in _positive_evidence.
def _denial_after(patterns):
    name = r"\s*(?:" + "|".join(patterns) + r")"
    return re.compile(r"(?:(?:\s*(?:,|/|&|\band\b|\bor\b)" + name + r"){0,9}(?=" + _QUALIFICATION_DENIED + r")"
                      r"|(?:\s*(?:/|&|\band\b|\bor\b)" + name + r"){0,9})" + NOT_HELD, re.IGNORECASE)


_DENIAL_AFTER = {term: _denial_after(patterns) for term, patterns in TRANSFERABLE_PHRASES.items()}


def _first_claim(keyword, pattern, text):
    for found in pattern.finditer(text):
        if not (_DENIAL_BEFORE.search(text[max(0, found.start() - 60):found.start()])
                or _DENIAL_AFTER[keyword].match(text, found.end())):
            return found
    return None


def find_bridges(resume_text, match_results, recommendations=None):
    """Return one bridge per missing job term that the CV may already show.

    recommendations, when given (analyze_requirements output), limits bridges
    to the terms the job actually asks for in a sentence.

    Each bridge: {"keyword", "display", "category", "cv_phrase", "suggestion"}.
    cv_phrase is the visitor's own wording, as written in their CV, so they can
    find it, with their own capitals. Denied skills ("no experience with
    triage") are not evidence.
    """
    text = resume_text or ""
    bridges = []
    for category, keyword in _missing_terms(match_results, recommendations):
        for pattern in _COMPILED.get(keyword, ()):
            found = _first_claim(keyword, pattern, text)
            if not found:
                continue
            phrase = " ".join(found.group(0).split())[:_MAX_PHRASE]
            name = display_keyword(keyword)
            bridges.append({
                "keyword": keyword,
                "display": name,
                "category": category,
                "cv_phrase": phrase,
                "suggestion": (f"Your CV says “{phrase}”. The job uses the words “{name}”. "
                               f"If that work really involved {name}, name it in that bullet so the link is clear. "
                               "Only claim what you did."),
            })
            break
    return bridges
