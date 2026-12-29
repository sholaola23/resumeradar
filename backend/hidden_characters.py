"""Takes out characters nobody can see, such as a zero-width space, that some
programs and web pages leave inside words. "Kuber\\u200bnetes" looks like
Kubernetes, but the matcher read two words and reported the skill as missing."""
import re

from backend.keyword_engine import (_WRAPPED_PHRASES, CERTIFICATIONS, EDUCATION_KEYWORDS, SOFT_SKILLS,
                                    TECHNICAL_SKILLS, TERM_ALIASES)

_SOFT_HYPHEN = "\u00ad"
_HIDDEN = _SOFT_HYPHEN + "\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff"
# Between two letters of Persian, Hindi, Thai and similar scripts, or two parts
# of an emoji, they change what the reader sees, so they stay.
_NEEDS_THEM = "\u0590-\u1cff\u2600-\u27bf\u2b00-\u2bff\ufb1d-\ufdff\ufe0f\ufe70-\ufefc\U0001f000-\U0001faff"
_RUN = f"(?:(?<![{_NEEDS_THEM}{_HIDDEN}])[{_HIDDEN}]++|(?<![{_HIDDEN}])[{_HIDDEN}]++(?![{_NEEDS_THEM}]))"
_HIDDEN_RUN = re.compile(f"({_RUN})")
_LOOSE_RUN = re.compile(rf"(?<=\s){_RUN}[ \t]*|{_RUN}")
# Some PDFs and web pages use the soft hyphen for a dash people can see.
_LONE_DASH = re.compile(rf"(?<!\S){_SOFT_HYPHEN}(?=[ \t])")
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_IN_WORD = r"[A-Za-z0-9\u00c0-\u024f_+#.]"
_BROKEN_WORD = re.compile(f"(?<!{_IN_WORD}){_IN_WORD}++(?:{_RUN}{_IN_WORD}++)+")

_VOCABULARY = TECHNICAL_SKILLS | SOFT_SKILLS | CERTIFICATIONS | EDUCATION_KEYWORDS
_PLAIN_ALIASES = {alias for aliases in TERM_ALIASES.values() for alias in aliases if re.fullmatch(r"[\w.+#]+", alias)}
_SKILLS = {term for term in _VOCABULARY if len(term) > 1} | _PLAIN_ALIASES | {"ml"}
_WORDS = {word for term in _SKILLS for word in term.split()}
_LONGEST_WORD = max(map(len, _WORDS)) + 1   # and a full stop
_MOST_WORDS = max(term.count(" ") for term in _SKILLS) + 1
_NEARBY = 80   # characters: more than the longest skill


def _known(word, words):
    if word == "R":   # but not the "r" of any other word
        return True
    word = word.lower()
    return word in words or word.rstrip(".") in words


def without_hidden(text):
    """`text` without its hidden characters."""
    if not _HIDDEN_RUN.search(text):
        return text
    text = _LONE_DASH.sub("-", text)
    return _LOOSE_RUN.sub("", _BROKEN_WORD.sub(_mend, text))


def _mend(match):
    """The parts of one broken word, joined again: "Type|Script" is TypeScript.
    A hidden character can also be all that parts two skills, as in a row of
    tags ("Power BI|Python|SQL"). Those get a space, so that they still count."""
    pieces = _HIDDEN_RUN.split(match.group(0))
    parts, runs = pieces[::2], pieces[1::2]
    words, gaps, at = [], [], 0
    while at < len(parts):
        word, end, joined = parts[at], at + 1, parts[at]
        for index in range(at + 1, len(parts)):
            joined += parts[index]
            if len(joined) > _LONGEST_WORD:
                break
            if _known(joined, _WORDS):
                word, end = joined, index + 1
        words.append(word)
        gaps += runs[end - 1:end]
        at = end
    text, (start, end) = match.string, match.span()
    line_before = text[max(0, start - _NEARBY):start].rpartition("\n")[2]
    line_after = text[end:end + _NEARBY].partition("\n")[0]
    mended = words[0]
    for index, run in enumerate(gaps):
        left, right = words[index], words[index + 1]
        ends_skill = _ends_skill(line_before + left if index == 0 else left)
        starts_skill = _starts_skill(right + line_after if index == len(gaps) - 1 else right)
        mended += _between(left, right, run, ends_skill, starts_skill) + right
    return mended


def _ends_skill(text):
    words = text.split()[-_MOST_WORDS:]
    return any(_known(" ".join(words[at:]), _SKILLS) for at in range(len(words)))


def _starts_skill(text):
    words = text.split()[:_MOST_WORDS]
    return any(_known(" ".join(words[:at + 1]).rstrip(",;:|/)"), _SKILLS) for at in range(len(words)))


def _between(left, right, run, ends_skill, starts_skill):
    gap = "-" if _SOFT_HYPHEN in run else " "
    if gap == "-" and _YEAR.search(left) and _YEAR.match(right):
        return gap   # "2019-2023"
    if (left.lower(), right.lower().rstrip(".")) in _WRAPPED_PHRASES:
        return gap   # "problem-solving"
    # "Excel|lent" is one word, "Python|Experience" is two.
    new_word = right[0].isupper() and (not left[-1].isupper() or right[1:2].islower()) or right[0].isdigit() and left[-1].isalpha()
    return gap if ends_skill and starts_skill or (ends_skill or starts_skill) and new_word else ""
