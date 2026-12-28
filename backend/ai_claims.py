"""Catches advice that says something is missing from a CV Claude did not see all of.

A long CV is cut before it goes to Claude (ai_input.PromptText). The prompt
says so, but a prompt is only a request. This is the check behind it: with the
part of the CV that was not sent in hand, it finds what a reply gets wrong. It
only runs when a CV was cut, so advice on a CV of normal length is untouched.

It is a word check, not an understanding of the sentence, so it can miss an
unusual way of putting it.
"""

import re

from backend.keyword_engine import _expand_education, extract_keywords_from_text

# What advice calls these, in small letters: "add an education section", "no
# degree is listed" about a CV that says "BSc".
_CALLED = {"education": {"education", "qualification", "qualifications", "degree"},
           "certifications": {"certification", "certifications", "certificate", "certificates"}}
# Capitalised words that name nothing: CV headings and months.
_NOT_NAMES = set("""skills skill projects project references experience employment work history profile summary tools
    technologies languages interests hobbies achievements awards training courses key other additional personal
    professional technical cv i january february march april may june july august september october november december
    jan feb mar apr jun jul aug sep sept oct nov dec present""".split()).union(*_CALLED.values())
_WORD = re.compile(r"[^\W_][\w+#]*(?:[.'-][\w+#]+)*")
_MAX_NAME_WORDS = 4

# Words that make a sentence about something the CV does not have.
_ABSENT = re.compile(r"\b(?:not|never|no|none|nothing|cannot|without|missing|omit(?:s|ted)?|absent|absence|lack(?:s|ed|ing)?|"
                     r"gaps?|yet|little|limited|minimal|weak|basic|fails?\s+to|unfamiliar|unclear|new\s+to|learn(?:ing)?)\b|n't\b",
                     re.IGNORECASE)
# Advice to put something in suggests that it is not there.
_SUGGESTS = re.compile(r"\b(?:adds?|adding|includ(?:e|ing)|mention|highlight|list|state|show|if\s+you)\b", re.IGNORECASE)

# The candidate saying what they can't do. No CV that was cut can back this up.
_HOW = r"(?:(?:yet|currently|personally|formally|directly|actually|really|professionally)\s+)*"
_ABILITY = r"(?:experience|knowledge|background|exposure|expertise|skills?|qualifications?|degree|certificat\w+)"
_DENIES = re.compile("|".join((
    rf"\bI\s+(?:do\s+not|don't)\s+{_HOW}(?:have|hold|possess)\b(?!\s+to\b).{{0,120}}\b{_ABILITY}\b",
    rf"\bI\s+(?:cannot|can't)\s+{_HOW}(?:claim|offer|point\s+to)\b.{{0,120}}\b{_ABILITY}\b",
    rf"\bI\s+have\s+(?:only\s+)?(?:no|little|limited|basic)\s+(?:[\w-]+\s+){{0,4}}{_ABILITY}\b",
    rf"\bI(?:'m|\s+am)\s+not\s+{_HOW}(?:familiar|experienced|certified|qualified|trained|proficient|fluent)\b",
    r"\bI(?:'m|\s+am)\s+(?:still\s+)?(?:new\s+to|unfamiliar\s+with)\b",
    r"\bI(?:'m|\s+am)\s+still\s+learning\b",
    r"\bI\s+lack\b",
    r"(?:\bnot|n't)\s+(?:yet\s+)?(?:part\s+of|in)\s+my\s+(?:toolkit|skill\s?set|repertoire)\b",
    r"\b(?:is|are|was|were|would\s+be|will\s+be)\s+(?:new|unfamiliar)\s+to\s+me\b",
    rf"\bmy\s+(?:CV|{_ABILITY})\b[^,;]{{0,80}}\b(?:does\s+not|doesn't|do\s+not|don't)\s+(?:yet\s+)?(?:include|mention|cover|extend)\b",
    rf"\bmy\s+{_ABILITY}\b[^,;]{{0,80}}\b(?:is|are)\s+(?:limited|basic|minimal)\b",
)), re.IGNORECASE)
# These also start good sentences ("I have never used an excuse"), so they
# count only when a skill or a name follows, or a bare word such as "dbt".
_NOT_A_BARE_WORD = re.compile(r"\s*(?:an?|the|my|your|our|their|this|that|it|any\w*|every\w*|what|how|why|who|when|where|if|whether|of|to)\b",
                              re.IGNORECASE)
_NEVER_USED = re.compile(rf"\bI(?:'ve|\s+have|\s+do)?\s*(?:not|haven't|don't|never|yet\s+to)\s+{_HOW}(?:know|used?|worked\s+with|"
                         r"learn(?:ed|t)?|stud(?:y|ied)|touched|come\s+across|trained\s+(?:in|on))\b(.*)", re.IGNORECASE | re.DOTALL)

# "Education: not stated in the CV" where a qualification should be.
_PLACEHOLDER = re.compile(r"(?:[\w ]{0,30}[:(]\s*)?(?:none|n/a|(?:not|no|none)\b.{0,60}\b(?:stated|listed|provided|given|shown|"
                          r"mentioned|included|available|specified|found|cv))\b.{0,30}", re.IGNORECASE)

_SENTENCE_END = re.compile(r"([\w.]*)[.!?][\"'\u2019\u201d)]*(\s+)(?=[\"'\u2018\u201c(]?[A-Z0-9])")
_SHORT_FORMS = set("e.g i.e mr mrs ms mx dr prof st ltd inc co corp plc approx vs ph.d no dept".split())


def _straight(text):
    return text.replace("\u2019", "'").replace("\u2018", "'")


def _heads(text, words):
    """True when a short line of text, such as "EDUCATION", has one of words."""
    return any(len(line.split()) <= 4 and words & {w.lower() for w in _WORD.findall(line)} for line in text.split("\n"))


class UnreadCV:
    """What only the part of a CV that Claude was not sent has in it."""

    def __init__(self, read, unread):
        self.cut = bool(unread.strip())
        self.terms, self._skills, self._sections = set(), set(), set()
        self._read, self._unread = "", ""
        if not self.cut:
            return
        in_read, in_unread = extract_keywords_from_text(read), extract_keywords_from_text(unread)
        for found in (in_read, in_unread):
            found["education"] = _expand_education(found["education"])  # "BSc" is a bachelor's degree
        # Our own keyword vocabulary, so "K8s" on the CV answers "Kubernetes".
        hard = {kind: in_unread[kind] - in_read[kind] for kind in ("technical_skills", "certifications", "education")}
        self._skills = set().union(*hard.values())
        self.terms = self._skills | (in_unread["soft_skills"] - in_read["soft_skills"])
        for kind, words in _CALLED.items():
            if (hard[kind] or _heads(unread, words)) and not _heads(read, words):
                self._sections |= words
        self._read, self._unread = self._padded(read), self._padded(unread)

    @staticmethod
    def _padded(text):
        """The words of text, to look a whole name up in. A word in small
        letters is marked, so "access to" does not count as "Access"."""
        return f" {' '.join(w.lower() if w != w.lower() else '~' + w for w in _WORD.findall(_straight(text)))} "

    def _named(self, text):
        """True when text has a name, such as a tool our vocabulary does not
        know, that is only in the unread part. "Google Sheets" there does not
        answer for "Google Cloud"."""
        run = []
        for piece in [*re.findall(r"[^\W_][\w+#.'-]*|[^\w\s]", _straight(text)), "."]:
            word = piece.rstrip(".'-")
            if word and word != word.lower():
                run.append(word.lower())
                if piece == word:
                    continue
            # The first word may only be the start of the sentence: "Add Snowplow".
            for name in (run, run[1:]):
                if 0 < len(name) <= _MAX_NAME_WORDS and not set(name) <= _NOT_NAMES:
                    whole = f" {' '.join(name)} "
                    if whole in self._unread and whole not in self._read:
                        return True
            run = []
        return False

    def _has(self, terms, text):
        found = extract_keywords_from_text(text, strict=True)
        return any(terms & words for words in found.values() if isinstance(words, set))

    def names(self, text):
        """True when text names something from the part Claude did not see."""
        return self.cut and (bool(self._sections & {w.lower() for w in _WORD.findall(text)})
                             or self._named(text) or self._has(self.terms, text))

    def contradicts(self, text):
        """True when advice says, or suggests, that something Claude did not
        see is not in the CV."""
        said = _straight(text)
        return self.cut and bool(_ABSENT.search(said) or _SUGGESTS.search(said)) and self.names(text)

    def disowns(self, sentence):
        """True when a letter has the candidate say they lack something."""
        if not self.cut:
            return False
        said = _straight(sentence)
        if _DENIES.search(said) or _ABSENT.search(said) and self._has(self._skills, sentence):
            return True
        never = _NEVER_USED.search(said)
        if not never:
            return False
        found = extract_keywords_from_text(never[1], strict=True)
        return bool(found["technical_skills"] or found["certifications"] or not _NOT_A_BARE_WORD.match(never[1])
                    or any(w != w.lower() and w.split("'")[0] != "I" for w in _WORD.findall(never[1])))

    def is_placeholder(self, text):
        """True for "Not stated in the CV" in place of a fact."""
        return self.cut and bool(_PLACEHOLDER.fullmatch(_straight(text).strip(" .()[]-")))


def _sentences(line):
    start = 0
    for end in _SENTENCE_END.finditer(line):
        if end[1].lower() not in _SHORT_FORMS:
            yield line[start:end.start(2)]
            start = end.end()
    yield line[start:]


def without(text, wrong):
    """(text without the sentences that wrong() is true of, whether any went)."""
    kept, taken_out = [], False
    for line in text.split("\n"):
        sentences = list(_sentences(line))
        right = [s for s in sentences if not wrong(s)]
        if len(right) == len(sentences):
            kept.append(line)
            continue
        taken_out = True
        if right:
            kept.append(" ".join(right))
    return (re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip(), True) if taken_out else (text, False)
