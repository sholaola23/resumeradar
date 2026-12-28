"""
PDF Text Module
Reads the text of a PDF that pypdf's page reader leaves out: answers typed into
a fillable form, text typed on top of a page, and words on the same line as
Hebrew or Arabic ones.

pypdf is imported where it is used, as in resume_parser.py.
"""

import functools


class CannotReadAll(Exception):
    """The file shows text that is kept in a form we can't read."""


_HIDDEN = 1 << 1 | 1 << 5   # flags of a field that isn't shown on screen
_PASSWORD = 1 << 13
# Fields shift what they show in from their edge, and round where it goes.
_NEARBY = 2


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


def _answer(field, check_time):
    """(what the field shows, where that is kept). Only text boxes and lists
    hold words: the rest are tick boxes, buttons and signatures."""
    levels = _field_and_parents(field, check_time)

    def setting(key):
        found = ((_look_up(level, key), level) for level in levels)
        return next((pair for pair in found if pair[0] is not None), (None, None))

    kind = setting('/FT')[0]
    if kind not in ('/Tx', '/Ch') or (kind == '/Tx' and (setting('/Ff')[0] or 0) & _PASSWORD):
        return '', None
    value, kept_in = setting('/V')
    if value is None:
        return '', None
    if kind == '/Tx':
        return _as_text(value), kept_in
    # An option can be stored as a code with the words that are shown for it.
    options = [option.get_object() for option in setting('/Opt')[0] or ()]
    shown = {_as_text(option[0].get_object()): _as_text(option[1].get_object())
             for option in options if isinstance(option, list)}
    chosen = [_as_text(one.get_object()) for one in (value if isinstance(value, list) else [value])]
    return '\n'.join(shown.get(one, one) for one in chosen), kept_in


def typed_on(page, already_read, check_time):
    """Yields (text, (left, bottom, right, top)) for each filled-in field on the
    page, and each piece of text typed on top of it. One answer can show in
    many places. `already_read` keeps track of those, across all the pages."""
    from pypdf.generic import NumberObject
    for note in _look_up(page, '/Annots') or ():
        check_time()
        note = note.get_object()
        kind = _look_up(note, '/Subtype') if isinstance(note, dict) else None
        if kind not in ('/Widget', '/FreeText') or (_look_up(note, '/F') or 0) & _HIDDEN:
            continue
        x1, y1, x2, y2 = (float(side.get_object()) for side in _look_up(note, '/Rect') or [NumberObject(0)] * 4)
        if x1 == x2 or y1 == y2:
            continue   # no size, so it isn't shown
        if kind == '/Widget':
            text, kept_in = _answer(note, check_time)
        else:
            contents = _look_up(note, '/Contents')
            text, kept_in = '' if contents is None else _as_text(contents), note
        if text.strip() and id(kept_in) not in already_read:
            already_read[id(kept_in)] = kept_in   # held, so its id isn't used again
            yield text, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))


def is_whole_form_missing(reader):
    """Adobe's older "dynamic" forms hold only a "Please wait" page. Adobe's own
    programs draw the real pages from a description kept beside it."""
    needs_drawing = _look_up(reader.root_object, '/NeedsRendering')
    return needs_drawing is not None and bool(needs_drawing.value)


def note_position(positions, operator, cm, tm):
    """Adds where the page is about to draw some text, or a part kept separately."""
    from pypdf._text_extraction import mult
    if operator in (b'Tj', b'TJ', b"'", b'"'):
        x, y = mult(tm, cm)[4:]
    elif operator == b'Do':
        x, y = cm[4:]
    else:
        return
    positions.add((round(x), round(y)))


def is_drawn(text, area, page_text, positions):
    """Whether the page itself also draws this answer, in the same place. Some
    programs do that and leave the field there too. `page_text` is the page's
    words with one space around each."""
    left, bottom, right, top = area
    return f" {' '.join(text.split())} " in page_text and any(
        left - _NEARBY <= x <= right + _NEARBY and bottom - _NEARBY <= y <= top + _NEARBY for x, y in positions)


@functools.cache
def keep_both_directions():
    """When a line changes between left-to-right and right-to-left text, pypdf 6
    drops the words before the change. This keeps them, as pypdf 7 does, and
    keeps the two apart: next to a Hebrew letter, "Python" isn't a word."""
    from pypdf._text_extraction._text_extractor import TextExtraction
    add_text = TextExtraction._handle_tj

    def adding_text(self, *args):
        *before, tell_visitor, sizes = args

        def keep(text, *where):   # called with the words being dropped
            self.output += text
            if self.output and not self.output[-1].isspace():
                self.output += ' '
            if tell_visitor is not None:
                tell_visitor(text, *where)
        return add_text(self, *before, keep, sizes)

    TextExtraction._handle_tj = adding_text
