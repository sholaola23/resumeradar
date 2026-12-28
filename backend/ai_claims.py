"""Catches advice that says something is missing from a CV Claude did not see all of.

A long CV is cut before it goes to Claude (ai_input.PromptText). The prompt
says so, but a prompt is only a request. This is the check behind it: with the
part of the CV that was not sent in hand, it finds what a reply gets wrong. It
only runs when a CV was cut, so advice on a CV of normal length is untouched.

It takes something out only on proof: a skill, qualification or name that is in
the unread part, and a phrase right beside it that says the person lacks it.
When it is not sure, the text stays. It does not check soft skills, years of
experience or general claims such as "no management experience".
"""

import re
from functools import cached_property

from backend.keyword_engine import CERTIFICATIONS, EDUCATION_KEYWORDS, CVTerms, extract_keywords_from_text

# What advice calls these, in small letters: "add an education section", "no
# degree is listed" about a CV that says "BSc".
_CALLED = {"education": {"education", "qualification", "qualifications", "degree"},
           "certifications": {"certification", "certifications", "certificate", "certificates"}}
# Capitalised words that name nothing: CV headings and months.
_NOT_NAMES = set("""skills skill projects project references experience employment work history profile summary tools
    technologies languages interests hobbies achievements awards training courses key other additional personal
    professional technical cv i january february march april may june july august september october november december
    jan feb mar apr jun jul aug sep sept oct nov dec present""".split()).union(*_CALLED.values())
_SECTION_WORDS = set().union(*_CALLED.values())
_WORD = re.compile(r"[^\W_][\w+#]*(?:[.'-][\w+#]+)*")
_MAX_NAME_WORDS = 4

# Each claim is one of these phrases with the name of the missing thing close
# by. A phrase alone, or a name elsewhere in the sentence, proves nothing.
_SAID = r"(?:mentioned|listed|shown|stated|included|evident|evidenced|demonstrated|visible|covered|present|named|there|on|in)"
_CV = r"(?:the|your|this)\s+CV"
# Advice, name after the phrase: "no evidence of Tableau", "add Tableau".
_LACKS = re.compile(r"\b(?:no(?!\s+need)|(?<!^do )not|none|cannot|missing|lack(?:s|ed|ing)?|absence\s+of|omits?|gaps?|little|limited|fails?\s+to|"
                    r"rather\s+than|instead\s+of)\b|(?<!^do)n't\b", re.IGNORECASE)
_SUGGESTS = re.compile(r"\b(?:add(?:ing)?|includ(?:e|ing)|mention|list|learn(?:ing)?|get(?:ting)?|gain(?:ing)?|if\s+you(?:'ve|\s+have)?)\b",
                       re.IGNORECASE)
# Advice, name before the phrase: "Tableau is not mentioned".
_IS_LACKING = re.compile(rf"\s*(?:\b(?:is|are|was|were)\s+(?:(?:not|never)\s+(?:\w+\s+){{0,2}}?{_SAID}|missing|absent)\b"
                         rf"|\b(?:isn't|aren't|wasn't)\s+(?:\w+\s+){{0,2}}?{_SAID}\b"
                         r"|\b(?:does\s+not|doesn't|do\s+not|don't)\s+appear\b"
                         rf"|,?\s*\b(?:which|but|and|yet)\s+{_CV}\s+(?:leaves?\s+out|lacks?|omits?|only|does\s+not|doesn't)\b"
                         rf"|:\s*(?:none|missing|absent|not\s+{_SAID})\b)", re.IGNORECASE)
# A letter, name after the phrase. The person must be the one who lacks it, so
# "colleagues who had not used Excel" is left alone.
_I = r"\bI(?:'(?:ve|m|d))?"
_ABILITY = r"(?:experience|knowledge|background|expertise|skills?|strengths?|CV)"
_I_LACK = re.compile("|".join((
    rf"{_I}\s+(?:(?:do|have|am|can|did|may|could|would|had)(?:\s+not|n't)|can't|cannot|not)\s+"
    r"(?:(?:yet|currently|personally|formally|directly|actually|really|professionally|ever|a|an|been)\s+)*(?=(?:know|ha(?:ve|d)|h[eo]ld|possess|"
    r"used?|work(?:ed)?|touched|stud(?:y|ied)|learn(?:ed|t)?|claim|offer|familiar|experienced|certified|qualified|trained|proficient|fluent)\b)",
    rf"{_I}\s+(?:have\s+)?(?:only\s+)?(?:no(?!\s+(?:trouble|difficulty|problem|doubt))|little|limited|basic|minimal|less)\b",
    rf"{_I}\s+(?:have\s+)?never\s+(?:used|worked|studied|held|trained|learn(?:ed|t))\b",
    rf"{_I}\s+(?:have\s+)?yet\s+to\b",
    r"\bI\s+lack\b",
    rf"{_I}\s+(?:am\s+)?(?:still\s+)?(?:new\s+to|unfamiliar\s+with|learning)\b",
    r"\b(?:keen|eager|like|want|hope|chance|need)\s+to\s+learn\b",
    r"\bup\s+to\s+speed\s+(?:on|with|in)\b",
    rf"\bmy\s+{_ABILITY}\b[^,;.]{{0,60}}?\b(?:rather\s+than|instead\s+of|not(?!\s+(?:just|only))|lacks?)\b",
    rf"\bmy\s+{_ABILITY}\b[^,;.]{{0,60}}?n't\b",
)), re.IGNORECASE)
# A letter, name before the phrase: "Tableau is new to me".
_IS_NOT_MINE = re.compile(r"\s*\b(?:(?:is|are|would\s+be)\s+(?:(?:still\s+)?(?:new|unfamiliar)\s+to\s+me|(?:still\s+)?(?:limited|basic|minimal))"
                          r"|(?:(?:is|are)\s+not|isn't|aren't)\s+(?:yet\s+)?(?:(?:\w+\s+){0,2}I\s+(?:use|know|have)|(?:part\s+of|in)\s+my))\b",
                          re.IGNORECASE)
# "No number in the Tableau bullet" is about the number. "Add your Tableau
# certificate to the profile" does not say the CV has none.
_ABOUT_SOMETHING_ELSE = re.compile(r"\b(?:how|why|what|who|where|when|whether|so|numbers?|figures?|metrics?|results?|outcomes?|"
                                   r"details?|dates?|years?|grades?|levels?|scale|size|amounts?|percentages?|impact)\b", re.IGNORECASE)
_YOUR = re.compile(r"\byour\b", re.IGNORECASE)
_NEAR = 6  # words
_TOKEN = re.compile(r"(?:[^\s;:!?.]|\.(?=\w))+|[;:!?.]")

# "Education: not stated in the CV" where a qualification should be.
_PLACEHOLDER = re.compile(r"(?:[\w ]{0,30}[:(]\s*)?(?:none|n/a|(?:not|no|none)\b.{0,60}\b(?:stated|listed|provided|given|shown|"
                          r"mentioned|included|available|specified|found|cv))\b.{0,30}", re.IGNORECASE)

_SENTENCE_END = re.compile(r"([\w.]*)[.!?][\"'\u2019\u201d)]*(\s+)(?=[\"'\u2018\u201c(]?[A-Z0-9])")
_SHORT_FORMS = set("e.g i.e mr mrs ms mx dr prof st ltd inc co corp plc approx vs ph.d no dept".split())


def _straight(text):
    return text.replace("\u2019", "'").replace("\u2018", "'")


def _near(words):
    """The first few words of a clause, without cutting a name in half."""
    near = []
    for word in words:
        if word in ";:!?." or len(near) >= _NEAR and not word[0].isupper():
            break
        near.append(word)
    return near


def _after(text, end):
    """The words just after a phrase, up to where another subject starts."""
    return _ABOUT_SOMETHING_ELSE.split(" ".join(_near(_TOKEN.findall(text[end:]))))[0]


def _before(text, start):
    """The words just before a phrase, or "" when they are about something else."""
    near = " ".join(reversed(_near(reversed(_TOKEN.findall(text[:start])))))
    return "" if _ABOUT_SOMETHING_ELSE.search(near) else near


def _heads(text, words):
    """True when a short line of text, such as "EDUCATION", has one of words."""
    return any(len(line.split()) <= 4 and words & {w.lower() for w in _WORD.findall(line)} for line in text.split("\n"))


class UnreadCV:
    """What only the part of a CV that Claude was not sent has in it."""

    def __init__(self, read, unread):
        self.cut = bool(unread.strip())
        self._texts = (read, unread)
        self._known = {}

    @cached_property
    def _terms(self):
        return [CVTerms(text) for text in self._texts]

    @cached_property
    def _names(self):
        return [self._padded(text) for text in self._texts]

    @cached_property
    def _sections(self):
        """What advice may call a section that only the unread part has."""
        words = set()
        for (kind, called), vocabulary in zip(_CALLED.items(), (EDUCATION_KEYWORDS, CERTIFICATIONS)):
            read, unread = self._texts
            if not _heads(read, called) and (_heads(unread, called) or any(self.has(kind, term) for term in vocabulary)):
                words |= called
        return words

    def has(self, kind, term):
        """True when a term we know is only in the part Claude did not see.
        "K8s" on the CV answers "Kubernetes", and "BSc" answers "degree"."""
        if (kind, term) not in self._known:
            read, unread = self._terms
            self._known[kind, term] = unread.has(kind, term) and not read.has(kind, term)
        return self._known[kind, term]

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
                    if whole in self._names[1] and whole not in self._names[0]:
                        return True
            run = []
        return False

    def names(self, text):
        """True when text names a skill, qualification or other name that is
        only in the part Claude did not see."""
        if not self.cut or not text:
            return False
        found = extract_keywords_from_text(text, strict=True)
        # Soft skills are left out: words such as "leadership" are too common
        # to prove that a sentence is wrong.
        return (any(self.has(kind, term) for kind in ("technical_skills", "certifications", "education") for term in found[kind])
                or self._named(text)
                or any(word in self._sections for word in {w.lower() for w in _WORD.findall(text)} & _SECTION_WORDS))

    def contradicts(self, text):
        """True when advice says that something Claude did not see is not in
        the CV, or tells the person to add it."""
        if not self.cut:
            return False
        said = _straight(text)
        return (any(self.names(_after(said, m.end())) for m in _LACKS.finditer(said))
                or any(self.names(_YOUR.split(_after(said, m.end()))[0]) for m in _SUGGESTS.finditer(said))
                or any(self.names(_before(said, m.start())) for m in _IS_LACKING.finditer(said)))

    def disowns(self, sentence):
        """True when a letter has the candidate say they lack something that
        is in the part Claude did not see."""
        if not self.cut:
            return False
        said = _straight(sentence)
        return (any(self.names(_after(said, m.end())) for m in _I_LACK.finditer(said))
                or any(self.names(_before(said, m.start())) for m in _IS_NOT_MINE.finditer(said)))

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
