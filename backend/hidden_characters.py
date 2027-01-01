"""Takes out characters nobody can see, such as a zero-width space, that some
programs and web pages leave inside words. "Kuber\\u200bnetes" looks like
Kubernetes, but the matcher read two words and reported the skill as missing."""
import re
from functools import cache, partial
from itertools import accumulate

from backend.keyword_engine import (_WRAPPED_PHRASES, ACTION_VERBS, CERTIFICATIONS, EDUCATION_KEYWORDS, SOFT_SKILLS,
                                    TECHNICAL_SKILLS, TERM_ALIASES, name_edges)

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
# "10-20 staff", but not part of a longer number such as a phone number or an ID.
_RANGE = re.compile(rf"(?<![\w+({_HIDDEN}])(?<!\d )(\d{{1,3}}){_SOFT_HYPHEN}(?=(\d{{1,3}})(?:[km%]\b)?(?![\w{_HIDDEN}])(?! ?\d))", re.IGNORECASE)
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_IN_WORD = r"[A-Za-z0-9\u00c0-\u024f\u0370-\u052f\u1e00-\u1fff_+#.]"
_BROKEN_WORD = re.compile(f"(?<!{_IN_WORD}){_IN_WORD}++(?:{_RUN}{_IN_WORD}++)+")

_VOCABULARY = TECHNICAL_SKILLS | SOFT_SKILLS | CERTIFICATIONS | EDUCATION_KEYWORDS
# "care plans?" stands for two spellings; aliases that need more of a pattern are left out.
_PLAIN_ALIASES = {spelling for aliases in TERM_ALIASES.values() for alias in aliases
                  for spelling in (re.sub(r"\w\?", "", alias), alias.replace("?", ""),
                                   alias.replace("[sz]", "s"), alias.replace("[sz]", "z"))
                  if re.fullmatch(r"[\w.+# &/'-]+", spelling)}
_SKILLS = {term for term in _VOCABULARY if len(term) > 1} | _PLAIN_ALIASES | {"ml"}
# Degree names the matcher finds by pattern, so they are in none of its lists.
_DEGREES = set("bachelors masters hons honours b.a b.sc m.sc ph.d b.eng m.eng ll.b ll.m bsc msc phd dphil d.phil mba beng meng "
               "btech mtech b.tech m.tech bcom mcom b.com m.com llb llm mphil m.phil mres m.res msci fdsc edd pgce hnd hnc postgraduate".split())
_SKILLS |= _DEGREES
# These count as "managed" and "developed". "led" is left out: it ends too many words.
_SKILLS |= ACTION_VERBS - {"led"} | {"manager", "developer"}
# Ordinary words that start with a skill, so "Excel|lent" is not Excel.
_ORDINARY = set("excellent excellence excelled excelling expressed expression restaurant restaurants restore restored "
                "restoration restructure restructured restructuring reaction reactions reactive leaning swiftly wording "
                "accessible accessibility accessed accessing".split())
_WORDS = {word for term in _SKILLS | _ORDINARY for word in re.split("[ /&-]", term)}
# "scikit-learn": a hidden character can stand where the hyphen should be.
_HYPHENATED = {pair for term in _SKILLS for word in term.split() for pair in zip(word.split("-"), word.split("-")[1:])}
# "mis|managed" and "un|rest" are one word.
_PREFIXES = {"re", "un", "mis", "pre", "co", "under", "over"}
# Joined to a skill, none of these makes an English word.
_LINKING = {"with", "and", "using"}
_LONGEST_WORD = max(map(len, _WORDS)) + 1   # and a full stop
_MOST_WORDS = max(term.count(" ") for term in _SKILLS) + 1
_NEARBY = 80   # characters: more than the longest skill


def _known(word, words):
    if word in ("R", "MA", "MEd", "BEd"):   # but not the "r", "ma" or "med" of any other word
        return True
    word = word.lower()
    return word in words or word.rstrip(".") in words


def without_hidden(text):
    """`text` without its hidden characters."""
    if not _HIDDEN_RUN.search(text):
        return text
    text = _RANGE.sub(_range, _LONE_DASH.sub("-", text))
    edges = cache(lambda: name_edges(text))   # slow, so only when it is needed, and once; gone when this returns
    return _LOOSE_RUN.sub("", _BROKEN_WORD.sub(partial(_mend, edges=edges), text))


def _range(match):
    """"10-20", but leave "20|19" and "Route 5|3" to be joined."""
    number = match.group(1) + match.group(2)
    before = match.string[max(0, match.start() - _NEARBY):match.start()]
    return match.group(0) if _YEAR.fullmatch(number) or _ends_skill(before + number) else match.group(1) + "-"


def _mend(match, edges):
    """The parts of one broken word, joined again: "Type|Script" is TypeScript.
    A hidden character can also be all that parts two skills, as in a row of
    tags ("Power BI|Python|SQL"). Those get a space, so that they still count."""
    pieces = _HIDDEN_RUN.split(match.group(0))
    parts, runs = pieces[::2], pieces[1::2]
    text, (start, end) = match.string, match.span()
    # Where each run of hidden characters starts and ends in the text.
    places = list(accumulate(map(len, pieces), initial=start))
    runs = list(zip(runs, places[1::2], places[2::2]))
    words, gaps, whole, at = [], [], [], 0
    if parts[0] in ("s", "S") and text[max(0, start - 1):start] in ("'", "\u2019"):
        words, gaps, whole, at = [parts[0]], runs[:1], [True], 1   # "Master's|3" is not S3
    while at < len(parts):
        word, after_word, joined = parts[at], at + 1, parts[at]
        for index in range(at + 1, len(parts)):
            joined += parts[index]
            keeps_hyphen = _hyphenated(parts[index - 1], parts[index]) and joined.lower() not in _VOCABULARY
            if keeps_hyphen or len(joined) > _LONGEST_WORD:
                break
            if _known(joined, _WORDS):
                word, after_word = joined, index + 1
        words.append(word)
        whole.append(after_word == at + 1)   # it was not broken itself
        gaps += runs[after_word - 1:after_word]
        at = after_word
    line_before = _HIDDEN_RUN.sub(" ", text[max(0, start - _NEARBY):start].rpartition("\n")[2])
    line_after = _HIDDEN_RUN.sub(" ", text[end:end + _NEARBY].partition("\n")[0])
    mended = words[0]
    for index, (run, run_start, run_end) in enumerate(gaps):
        left, right = words[index], words[index + 1]
        before = line_before + left if index == 0 else left
        after = right + line_after if index == len(gaps) - 1 else right
        # "360-degree" is not a qualification.
        gap = "-" if _SOFT_HYPHEN in run and not {left.lower(), right.lower()} & {"degree", "degrees"} else " "
        between = _between(left, right, before, after, gap, whole[index], whole[index + 1])
        if between is None:
            between = ""
            if _may_part(left, right, after):
                starts, ends = edges()
                if _hides_a_name(left, right, before, after, run_start in ends, run_end in starts):
                    between = gap
        mended += between + right
    return mended


def _ends_skill(text):
    """The longest skill at the end of `text`, or ""."""
    words = text.split()[-_MOST_WORDS:]
    endings = (re.sub(r"['\u2019]s$", "", " ".join(words[at:])) for at in range(len(words)))
    return next((ending for ending in endings if _known(ending, _SKILLS)), "")


def _starts_skill(text):
    words = text.split()[:_MOST_WORDS]
    starts = (re.sub(r"(?:['\u2019]s)?[,;:|/)]*$", "", " ".join(words[:count])) for count in range(len(words), 0, -1))
    return next((start for start in starts if _known(start, _SKILLS)), "")


def _hyphenated(left, right):
    return (left.lower(), right.lower().rstrip(".")) in _HYPHENATED


def _between(left, right, before, after, gap, left_whole, right_whole):
    """What goes between two words: nothing, a hyphen or `gap`, or None when
    the lists here can't tell. `before` and `after` are the same words with the
    rest of the line. A word that is not whole was itself broken by hidden
    characters."""
    if _hyphenated(left, right):
        return "-"
    if (left.lower(), right.lower().rstrip(".")) in _WRAPPED_PHRASES:
        return gap   # "problem-solving"
    if left.lower() in _PREFIXES and right[0].islower() or right == "ial":
        return ""
    ends_skill, starts_skill = _ends_skill(before), _starts_skill(after)
    if ends_skill and (starts_skill or right[0].isdigit()) or starts_skill and left[-1].isdigit():
        return gap   # "Python|SQL", "SOC 2|2022"
    if gap == "-" and left.isupper() and right.isupper() and "MA" in (left, right):
        return ""   # "MA-JOR", hyphenated in capitals, is not a master's
    if left[-1].isdigit() and right[0].isdigit():
        return gap if _YEAR.search(left) and _YEAR.match(right) else ""
    if left[-1].isalpha() and right[0].isdigit() or left[-1].isdigit() and right[0].isalpha():
        return gap   # "Mathematics|2019"
    if ends_skill and right.lower() in _LINKING or starts_skill and left.lower() in _LINKING:
        return gap
    # A capital by itself is a tag or an initial: "C|Python", "SQL|C", "R|French".
    # Before a short word in lower case it is the start of one word, as in "C|lean".
    if left_whole and right_whole and (_is_capital(right) and right != "S" and ends_skill or _is_capital(left) and (
            right[:2].istitle() or starts_skill and (len(starts_skill) > 5 or not right[0].islower()))):
        return gap
    # One skill and a word nobody listed: "Python|developer". A single letter
    # is part of the word, as in "API|s", and so is a short piece in lower case.
    # "re|act|ed" is one word too: only a skill that is whole stands alone.
    alone = (left_whole and _stands_alone(ends_skill) and len(right) > 1
             or right_whole and _stands_alone(starts_skill) and len(before.split()[-1]) > 1)   # "R&D|Python"
    new_word = (ends_skill or starts_skill) and left[-1].islower() and right[0].isupper()
    return gap if alone or new_word else None


def _may_part(left, right, after):
    """False where a single letter belongs to the word beside it."""
    if len(left) == len(right) == 1 or "R" in (left, right) and (left + right).isupper():   # "YOU|R"
        return False
    # "MANAGER|S" and "API|s", but not "in|t-sql".
    return len(right) > 1 or right == "a" or _is_capital(right) and right != "S" or bool(re.match(r"\w[-&]\w", after))


def _hides_a_name(left, right, before, after, name_ends, name_starts):
    """True if joining the two would hide a name the matcher finds as the text
    stands, such as "Leeds|Reconciliation" or "AML|Sanctions". The lists here
    don't hold every spelling it counts, so this goes by what it found."""
    before, after = before.split()[-1], after.split()[0]
    if len(before) == 1 and left not in ("a", "A", "I") and (not name_ends or right[0].islower()):
        return False   # "c|lean", "R|unning"
    return name_ends and not _word_piece(before) or name_starts and not _word_piece(after)


def _word_piece(word):
    """"ts" counts as TypeScript and "led" as managed, but both also end
    ordinary words: "clien|ts", "schedu|led", "rewa|rds"."""
    return word in ("led", "rds") or len(word) < 3 and word.isalpha() and word.islower()


def _is_capital(word):
    return len(word) == 1 and word.isupper()


def _stands_alone(skill):
    return skill not in ("R", "Go") and (len(skill) > 3 or bool(skill) and not (skill.isalpha() and skill.islower()))
