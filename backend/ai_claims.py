"""Catches advice that says something is missing from a CV Claude did not see all of.

A long CV is cut before it goes to Claude (ai_input.PromptText). The prompt
says so, but a prompt is only a request. This is the check behind it: with the
part of the CV that was not sent in hand, it finds what a reply gets wrong. It
only runs when a CV was cut, so advice on a CV of normal length is untouched.

It is a word check, not an understanding of the sentence. When in doubt it
drops the sentence: a lost tip costs less than an untrue one.
"""

import re

from backend.keyword_engine import ACTION_VERBS, extract_keywords_from_text

_KINDS = ("technical_skills", "soft_skills", "certifications", "education")
# What advice calls these, in small letters: "add an education section", "no
# degree is listed" about a CV that says "BSc".
_CALLED = {"education": {"education", "qualification", "degree"}, "certifications": {"certification", "certificate"}}
_SECTIONS = set().union(*_CALLED.values(), {"volunteering", "publication"})
_NOT_NAMES = {verb.lower() for verb in ACTION_VERBS} | set(
    "january february march april may june july august september october november december".split())
_WORD = re.compile(r"[^\W_][\w+#]*(?:[.'&/-][\w+#]+)*")

# Words that make a sentence about something the CV does not have.
_ABSENT = re.compile(r"\b(?:not|never|no|none|nothing|without|missing|omits?|absent|absence|lack(?:s|ed|ing)?|gaps?|yet|"
                     r"unfamiliar|unclear|new to|learn(?:ing)?)\b|n't\b", re.IGNORECASE)
# Advice to put something in suggests that it is not there.
_SUGGESTS = re.compile(r"\b(?:adds?|adding|includ(?:e|ing)|if you)\b", re.IGNORECASE)

# The candidate saying what they can't do. No CV that was cut can back this up.
_HOW = r"(?:(?:yet|currently|personally|formally|directly|actually|really|professionally)\s+)*"
_ABILITY = r"(?:experience|knowledge|background|exposure|expertise|skills?|qualifications?|degree|certificat\w+)"
_DENIES = re.compile("|".join((
    rf"\bI\s+(?:do\s+not|don't)\s+{_HOW}know\b(?!\s+of\b)",
    rf"\bI\s+(?:do\s+not|don't)\s+{_HOW}(?:have|hold|possess)\b(?!\s+to\b).{{0,120}}\b{_ABILITY}\b",
    rf"\bI\s+have\s+(?:no|little|limited)\s+(?:[\w-]+\s+){{0,4}}{_ABILITY}\b",
    rf"\bI(?:'ve|\s+have)?\s*(?:not|haven't|never|yet\s+to)\s+{_HOW}(?:used?|work(?:ed)?\s+(?:with|in|on)|learn(?:ed|t)?|"
    r"stud(?:y|ied)|touched|come\s+across|trained\s+(?:in|on))\b",
    rf"\bI(?:'m|\s+am)\s+not\s+{_HOW}(?:familiar|experienced|certified|qualified|trained|proficient|fluent)\b",
    r"\bI(?:'m|\s+am)\s+(?:still\s+)?(?:new\s+to|unfamiliar\s+with)\b",
    r"\bI(?:'m|\s+am)\s+still\s+learning\b",
    r"\bI\s+lack\b",
    r"\b(?:is|are|was|were|would\s+be|will\s+be)\s+(?:new|unfamiliar)\s+to\s+me\b",
    rf"\bmy\s+(?:CV|{_ABILITY})\b[^,;]{{0,80}}\b(?:does\s+not|doesn't|do\s+not|don't)\s+(?:yet\s+)?(?:include|mention|cover|extend)\b",
)), re.IGNORECASE)

# "Education: not stated in the CV" where a qualification should be.
_PLACEHOLDER = re.compile(r"(?:[\w ]{0,30}[:(]\s*)?(?:none|n/a|(?:not|no|none)\b.{0,60}\b(?:stated|listed|provided|given|shown|"
                          r"mentioned|included|available|specified|found|cv))\b.{0,30}", re.IGNORECASE)

# The end of a sentence, but not of "e.g." or "Example Ltd."
_SENTENCE_END = re.compile(r"(?<=[.!?])(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bLtd\.)(?<!\bInc\.)(?<!\bCo\.)(?<!\bDr\.)(?<!\bSt\.)"
                           r"\s+(?=[\"'\u2018\u201c(]?[A-Z0-9])")


def _straight(text):
    return text.replace("\u2019", "'").replace("\u2018", "'")


def _terms(found):
    return {term for kind in _KINDS for term in found[kind]}


class UnreadCV:
    """What only the part of a CV that Claude was not sent has in it."""

    def __init__(self, read, unread):
        self.cut = bool(unread.strip())
        self.terms, self._names, self._sections = set(), set(), set()
        if not self.cut:
            return
        # Our own keyword vocabulary, so "K8s" on the CV answers "Kubernetes".
        in_read, in_unread = extract_keywords_from_text(read), extract_keywords_from_text(unread)
        self.terms = _terms(in_unread) - _terms(in_read)
        seen = {word.lower() for word in _WORD.findall(_straight(read))}
        words = _WORD.findall(_straight(unread))
        # Names of tools, employers and courses that the vocabulary does not know.
        self._names = {w.lower() for w in words if w != w.lower() and len(w) > 1} - seen - _NOT_NAMES
        self._sections = {w.lower().removesuffix("s") for w in words} & _SECTIONS
        for kind, names in _CALLED.items():
            if in_unread[kind] and not in_read[kind]:
                self._sections |= names
        self._sections -= {w.removesuffix("s") for w in seen}

    def names(self, text):
        """True when text names something from the part Claude did not see."""
        words = _WORD.findall(_straight(text))
        return (any(w != w.lower() and w.lower() in self._names for w in words)
                or any(w.lower().removesuffix("s") in self._sections for w in words)
                or bool(self.terms and self.terms & _terms(extract_keywords_from_text(text, strict=True))))

    def contradicts(self, text):
        """True when advice says, or suggests, that something Claude did not
        see is not in the CV."""
        said = _straight(text)
        return self.cut and bool(_ABSENT.search(said) or _SUGGESTS.search(said)) and self.names(text)

    def disowns(self, sentence):
        """True when a letter has the candidate say they lack something."""
        return self.cut and (bool(_DENIES.search(_straight(sentence)))
                             or bool(_ABSENT.search(_straight(sentence))) and self.names(sentence))

    def is_placeholder(self, text):
        """True for "Not stated in the CV" in place of a fact."""
        return self.cut and bool(_PLACEHOLDER.fullmatch(_straight(text).strip(" .()[]-")))


def without(text, wrong):
    """text without the sentences that wrong() is true of, line by line."""
    kept = []
    for line in text.split("\n"):
        sentences = _SENTENCE_END.split(line)
        right = [s for s in sentences if not wrong(s)]
        if len(right) == len(sentences):
            kept.append(line)
        elif right:
            kept.append(" ".join(right))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
