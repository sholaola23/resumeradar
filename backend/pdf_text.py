"""
PDF Text Module
Reads the text of a PDF that pypdf's page reader leaves out: answers typed into
a fillable form, text typed on top of a page, and words on the same line as
Hebrew or Arabic ones.

pypdf is imported where it is used, as in resume_parser.py.
"""

import functools
import re


class CannotReadAll(Exception):
    """The file shows text that is kept in a form we can't read."""


_HIDDEN = 1 << 1 | 1 << 5   # flags of a field that isn't shown on screen
_PASSWORD = 1 << 13
# How far outside its box, in points, a drawn answer may start.
_NEARBY = 2


def _has(flags, wanted):
    return isinstance(flags, int) and bool(flags & wanted)


def _look_up(holder, key):
    from pypdf.generic import NullObject
    value = holder[key] if key in holder else None
    return None if isinstance(value, NullObject) else value


def _field_and_parents(field, check_time):
    """A field gets any setting it doesn't have itself from the ones above it."""
    levels, seen = [], set()
    while field is not None:
        check_time()
        if id(field) in seen:
            raise CannotReadAll('fields that belong to each other')
        seen.add(id(field))
        levels.append(field)
        field = _look_up(field, '/Parent')
    return levels


def _as_text(value):
    from pypdf.generic import NameObject, StreamObject, create_string_object
    if isinstance(value, StreamObject):   # how a long answer may be kept
        value = create_string_object(value.get_data())
    if not isinstance(value, str) or isinstance(value, NameObject):
        raise CannotReadAll(type(value).__name__)
    return '\n'.join(value.splitlines())   # Acrobat ends a line with \r


def _words_shown_for(chosen, options):
    """An option can be stored as a code with the words that are shown for it."""
    for option in options:
        option = option.get_object()
        if isinstance(option, list) and len(option) == 2 and option[0].get_object() == chosen:
            return _as_text(option[1].get_object())
    return chosen


def _answer(field, check_time):
    """(what the field shows, where that is kept). Only text boxes and lists
    hold words: the rest are tick boxes, buttons and signatures."""
    levels = _field_and_parents(field, check_time)

    def setting(key):
        found = ((_look_up(level, key), level) for level in levels)
        return next((pair for pair in found if pair[0] is not None), (None, None))

    kind = setting('/FT')[0]
    value, kept_in = setting('/V')
    if value is None or kind not in ('/Tx', '/Ch') or (kind == '/Tx' and _has(setting('/Ff')[0], _PASSWORD)):
        return '', None
    if kind == '/Tx':
        return _as_text(value), kept_in
    chosen = [_as_text(one.get_object()) for one in (value if isinstance(value, list) else [value])]
    options = setting('/Opt')[0] or ()
    return '\n'.join(_words_shown_for(one, options) for one in chosen if one), kept_in


def typed_on(page, already_read, check_time):
    """Yields (text, (left, bottom, right, top)) for each filled-in field on the
    page, and each piece of text typed on top of it. One answer can show in
    many places. `already_read` keeps track of those, across all the pages.

    Nothing is asked of a field with no answer, so a fault in one doesn't
    refuse the CV."""
    for note in _look_up(page, '/Annots') or ():
        check_time()
        note = note.get_object()
        kind = _look_up(note, '/Subtype') if isinstance(note, dict) else None
        if kind not in ('/Widget', '/FreeText') or _has(_look_up(note, '/F'), _HIDDEN):
            continue
        if kind == '/Widget':
            text, kept_in = _answer(note, check_time)
        else:
            contents = _look_up(note, '/Contents')
            text, kept_in = '' if contents is None else _as_text(contents), note
        if not text.strip() or id(kept_in) in already_read:
            continue
        box = _look_up(note, '/Rect')
        if box is None:
            continue
        x1, y1, x2, y2 = (float(side.get_object()) for side in box)
        if x1 != x2 and y1 != y2:   # with no size, it isn't shown
            already_read[id(kept_in)] = kept_in   # held, so its id isn't used again
            yield text, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))


def is_whole_form_missing(reader):
    """Adobe's older "dynamic" forms hold only a "Please wait" page. Adobe's own
    programs draw the real pages from a description kept beside it."""
    needs_drawing = _look_up(reader.root_object, '/NeedsRendering')
    return needs_drawing is not None and bool(needs_drawing.value)


def places_of(cm, tm):
    """Where on the page some text may start: for a part that is kept
    separately, pypdf also passes on where the text before it was."""
    from pypdf._text_extraction import mult
    return mult(tm, cm)[4:], cm[4:]


def is_drawn(answer, area, page_text, drawn):
    """Whether the page itself also draws this answer, in the same place. Some
    programs do that and leave the field there too. `drawn` is each piece of
    the page's text and the places it may start."""
    def bare(text):
        return ''.join(text.split())

    if bare(answer) not in page_text:   # quick, and settles nearly all of them
        return False
    left, bottom, right, top = area
    inside = (text for text, places in drawn if any(
        left - _NEARBY <= x <= right + _NEARBY and bottom - _NEARBY <= y <= top + _NEARBY for x, y in places))
    return bare(''.join(inside)) == bare(answer)


_RIGHT_TO_LEFT = '\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc'
_DIRECTIONS_MEET = re.compile(
    f'(?<=[{_RIGHT_TO_LEFT}])(?=[A-Za-z0-9.#+])|(?<=[A-Za-z0-9.#+])(?=[{_RIGHT_TO_LEFT}])')


@functools.cache
def keep_both_directions():
    """When a line changes between left-to-right and right-to-left text, pypdf 6
    drops the words before the change. This keeps them, as pypdf 7 does.

    Signs that start a piece, such as the full stop in ".NET", stay with the word
    they touch. A right-to-left piece is drawn from its left end, so signs at its
    start are read after it. pypdf turns those before English back to front."""
    from pypdf._text_extraction._text_extractor import TextExtraction
    add_text = TextExtraction._handle_tj

    def adding_text(self, *args):
        *before, tell_visitor, sizes = args
        after_right_to_left, starts_piece, signs = self.rtl_dir, not self.text.strip(), ''

        def keep(text, *where):   # called with the words being dropped
            nonlocal signs
            if tell_visitor is not None:
                tell_visitor(text, *where)
            if starts_piece and not any(map(str.isalnum, text)):
                text = text[::-1]
                if not after_right_to_left:
                    text, signs = '', text
            else:
                text, signs = text + signs, ''
            self.output += text

        text, *rest = add_text(self, *before, keep, sizes)
        return text + signs, *rest

    TextExtraction._handle_tj = adding_text


def keep_directions_apart(text):
    """Put a space where Hebrew or Arabic touches English: next to a Hebrew
    letter, "Python" isn't a word, and neither is ".NET" or "C#"."""
    return _DIRECTIONS_MEET.sub(' ', text)
