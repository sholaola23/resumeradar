"""
Word Text Module
Reads all the text a person sees in a Word CV, wherever Word keeps it: the
page, text boxes, fill-in fields (content controls), tables inside tables,
headers, footers, footnotes, SmartArt, charts and tracked insertions.

python-docx only gives the plain paragraphs and the outer tables, so this
walks the file's XML itself. It goes into every element it doesn't know:
a new kind of wrapper is then read, not silently left out of the score.

Text that Word is told to hide is left out. White or tiny text is not: it may
be on a coloured block, so it counts.

Words inside a picture, and ActiveX controls, can't be read or noticed: many
CVs have harmless ones, such as a photo or a control pasted from a web page.
"""


import re


class CannotReadAll(Exception):
    """The file shows text that is kept in a form we can't read."""


_W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
_A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
_C = '{http://schemas.openxmlformats.org/drawingml/2006/chart}'
_DGM = '{http://schemas.openxmlformats.org/drawingml/2006/diagram}'
_M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
_MC = '{http://schemas.openxmlformats.org/markup-compatibility/2006}'
_O = '{urn:schemas-microsoft-com:office:office}'
_R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
_WP = '{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}'
_V = '{urn:schemas-microsoft-com:vml}'
_CX = '{http://schemas.microsoft.com/office/drawing/2014/chartex}'

# Series and names switched off with a chart's filter.
_FILTERED_OUT = '{http://schemas.microsoft.com/office/drawing/2012/chart}filtered'

_ROW, _CELL, _TABLE = _W + 'tr', _W + 'tc', _W + 'tbl'
_RUNS = {_W + 'r', _M + 'r'}
_WORDART, _DROP_DOWN, _OBJECT = _V + 'textpath', _W + 'ddList', _O + 'OLEObject'
_TEXT = {_W + 't', _A + 't', _M + 't', _C + 'v'}
_AS_TEXT = {_W + 'tab': '\t', _W + 'ptab': '\t', _W + 'cr': '\n', _A + 'br': '\n', _W + 'noBreakHyphen': '-'}
# Read as a space, so the words around them aren't joined: a symbol from Word's
# Insert Symbol box (often a bullet), and a picture or object set in the line.
_GAPS = {_W + 'sym', _WP + 'inline', _W + 'object'}
# A page or column break. It starts a new line, unless there is a space beside
# it: then it may fall inside "machine learning". The mark is a kind of space
# that XML can't hold, so no CV has it.
_BREAK = '\f'
_BREAK_BETWEEN_WORDS = re.compile(r'(?<=\S)\f+(?=\S)')
# Read on lines of their own, after the text around them.
_BLOCKS = {_W + 'p', _A + 'p', _C + 'pt', _C + 'tx', _WORDART, _TABLE, _ROW, _CELL}
# Settings, and text that isn't part of the CV: deleted or moved away with
# Track Changes on, a chart's numbers, and the reading aid above a character.
_SKIP = {_W + name for name in (
    'del', 'moveFrom', 'rt', 'pPr', 'rPr', 'sdtPr', 'sdtEndPr', 'tblPr', 'tblGrid', 'tblPrEx', 'trPr', 'tcPr',
    'sectPr')} | {_A + 'pPr', _A + 'rPr', _C + 'numCache', _C + 'numLit'}
# Other documents placed inside this one, a newer kind of chart, and shapes
# drawn on a chart.
_UNREADABLE = {_W + 'altChunk', _W + 'subDoc', _CX + 'chart', _C + 'userShapes'}
# Drawings whose text is in a separate part of the file, and what points to it.
_KEPT_ELSEWHERE = {_C + 'chart': _R + 'id', _DGM + 'relIds': _R + 'dm'}

# Objects that show as an icon or a picture, whatever their DrawAspect says.
# Word often saves an attached file as a Package shown as "Content".
# The start of each program's name: a version number may follow.
_NO_TEXT_SHOWN = ('Package', 'PBrush', 'Paint.Picture', 'StaticDib', 'MSPhotoEd', 'Photoshop.Image',
                  'MS_ClipArt_Gallery')
# A template's prompts for text nobody typed are left out, except its headings,
# which are right as they are: prompts made only of these words. None of them
# is a skill, so "Leadership experience" and "List your skills" are left out.
_HEADING_WORDS = set("""
    experience education skills summary profile objective objectives projects certifications certificates
    qualifications awards achievements accomplishments activities interests hobbies references contact history
    employment competencies abilities strengths expertise training background statement licences licenses
    publications courses memberships affiliations internships details information highlights areas
    work professional relevant key core technical it computer digital soft transferable language languages other
    additional career personal volunteer volunteering voluntary academic industry practical extracurricular
    previous recent current special about me my and of""".split())


def _is_on(setting):
    return setting is not None and setting.get(_W + 'val') not in ('0', 'false', 'off')


def _shows_text(element):
    """Whether there is anything in `element` that _walk would read or refuse."""
    return any(found.tag not in _TEXT or (found.text or '').strip()
               for found in element.iter(*_TEXT, *_UNREADABLE, *_KEPT_ELSEWHERE, _WORDART, _DROP_DOWN, _OBJECT))


def _is_unfilled(field):
    """Whether a fill-in field still holds only the template's prompt, such as "[Skills you have]"."""
    if not _is_on(field.find(f'{_W}sdtPr/{_W}showingPlcHdr')):
        return False
    prompt = ''.join(t.text or '' for t in field.iter(_W + 't')).lower()
    return not set(re.findall(r'\w+', prompt)) <= _HEADING_WORDS


def _is_floating(picture):
    """Whether an old-style picture is placed on the page, not in the line."""
    return any('position:absolute' in shape.get('style', '') for shape in picture)


def _is_unreadable(element):
    if element.tag == _OBJECT:
        return element.get('DrawAspect') != 'Icon' and not element.get('ProgID', '').startswith(_NO_TEXT_SHOWN)
    return element.tag in _UNREADABLE


def _choice(drop_down):
    """What is chosen in an old-style drop-down field, which only stores its number."""
    chosen = drop_down.find(_W + 'result')
    if chosen is None:
        chosen = drop_down.find(_W + 'default')
    entries = drop_down.findall(_W + 'listEntry')
    number = 0 if chosen is None else int(chosen.get(_W + 'val'))
    return entries[number].get(_W + 'val') if entries else ''


def _hiding_styles(doc):
    """The ids of the styles that hide their text. A style without the setting
    takes it from the one it is based on. None stands for the paragraph style
    used where a paragraph names none."""
    styles = {style.get(_W + 'styleId'): style for style in doc.styles.element.iter(_W + 'style')
              if style.get(_W + 'styleId')}
    hides = {}
    for name in styles:
        chain = []
        while name in styles and name not in hides:
            hides[name] = False   # until known, and if styles are based on each other
            chain.append(name)
            setting = styles[name].find(f'{_W}rPr/{_W}vanish')
            if setting is not None:
                hides[name] = _is_on(setting)
                break
            based_on = styles[name].find(_W + 'basedOn')
            name = None if based_on is None else based_on.get(_W + 'val')
        hides.update(dict.fromkeys(chain, hides.get(name, False)))
    found = {name for name, hidden in hides.items() if hidden}
    if any(styles[name].get(_W + 'type') == 'paragraph' and styles[name].get(_W + 'default') in ('1', 'true', 'on')
           for name in found):
        found.add(None)
    return found


class _Part:
    """One part of the file: the page, a header, the footnotes."""

    def __init__(self, part, hiding):
        self.part = part
        self.hiding = hiding   # from _hiding_styles
        self.paragraph, self.by_paragraph = None, False   # the last one, and whether its style hides text
        self.drawings = set()   # those already read

    def lines(self, root, tables=None):
        """The text of each paragraph and table row inside `root`. If `tables`
        is a list, outer tables are added to it instead, to be read later."""
        lines = []
        text, blocks = [], []
        self._walk(root, text, blocks)
        if text:
            lines.append(''.join(text))
        for block in blocks:
            if block.tag == _TABLE and tables is not None:
                tables.append(block)
            else:
                self._read(block, lines)
        return lines

    def _read(self, block, lines):
        text, blocks = [], []
        self._walk(block, text, blocks)
        if block.tag == _ROW:
            if block.find(f'{_W}trPr/{_W}del') is None:
                top = next(next(block.iterancestors(_TABLE)).iter(_ROW)) is block
                cells = ('\n'.join(self.lines(cell)).strip() for cell in blocks
                         if top or not self._is_merged_away(cell))
                lines.append(' | '.join(cell for cell in cells if cell))
            return
        if block.tag != _TABLE:
            lines.append(block.get('string', '') if block.tag == _WORDART else ''.join(text))
        start = len(lines)
        for inner in blocks:
            self._read(inner, lines)
        if block.tag == _C + 'chartSpace':   # each series repeats the labels
            lines[start:] = dict.fromkeys(lines[start:])

    @staticmethod
    def _is_merged_away(cell):
        """Word shows a merged cell once, as the top one, so any text left in
        the ones below it doesn't show. The top row has nothing to merge into."""
        merge = cell.find(f'{_W}tcPr/{_W}vMerge')
        return merge is not None and merge.get(_W + 'val', 'continue') == 'continue'

    def _is_hidden(self, run):
        """Whether Word is told to hide this text, by the text's own setting or
        by one of its styles. If both its styles hide it, Word shows it."""
        settings = run.find(_W + 'rPr')
        own = None if settings is None else settings.find(_W + 'vanish')
        if own is not None:
            return _is_on(own)
        if not self.hiding:
            return False
        style = None if settings is None else settings.find(_W + 'rStyle')
        by_text_style = style is not None and style.get(_W + 'val') in self.hiding
        paragraph = next(run.iterancestors(_W + 'p'), None)
        if paragraph is not None and paragraph is not self.paragraph:
            style = paragraph.find(f'{_W}pPr/{_W}pStyle')
            self.paragraph = paragraph
            self.by_paragraph = (None if style is None else style.get(_W + 'val')) in self.hiding
        return by_text_style != (paragraph is not None and self.by_paragraph)

    def _walk(self, element, text, blocks):
        """Adds the text directly in `element` to `text`, and the paragraphs,
        tables, rows and cells found on the way to `blocks`."""
        for child in element:
            tag = child.tag
            if tag in _GAPS or tag == _W + 'pict' and not _is_floating(child):
                text.append(' ')
            if tag in _TEXT:
                text.append(child.text or '')
            elif tag in _BLOCKS:
                blocks.append(child)
            elif tag in _SKIP or str(tag).startswith(_FILTERED_OUT):
                continue
            elif tag in _AS_TEXT:
                text.append(_AS_TEXT[tag])
            elif tag == _W + 'br':
                text.append('\n' if child.get(_W + 'type', 'textWrapping') == 'textWrapping' else _BREAK)
            elif tag == _MC + 'AlternateContent':
                self._walk_one_version(child, text, blocks)
            elif tag == _W + 'sdt' and _is_unfilled(child):
                text.append(' ')
            elif tag == _DROP_DOWN:
                text.append(_choice(child))
            elif tag in _RUNS and self._is_hidden(child):
                self._walk(child, [], blocks)   # Word may still show a text box placed here
            elif tag in _KEPT_ELSEWHERE and child.get(_KEPT_ELSEWHERE[tag]):   # a chart's own part has a c:chart too
                self._add_drawing(child.get(_KEPT_ELSEWHERE[tag]), blocks)
            elif _is_unreadable(child):
                raise CannotReadAll(tag)
            else:
                self._walk(child, text, blocks)

    def _walk_one_version(self, element, text, blocks):
        """Word saves a text box twice, for new and old versions of Word."""
        its_text = []
        for version in element:
            its_text, its_blocks = [], []
            self._walk(version, its_text, its_blocks)
            if ''.join(its_text).strip() or any(map(_shows_text, its_blocks)):
                text += its_text
                blocks += its_blocks
                return
        if its_text:   # an icon in the line
            text.append(' ')

    def _add_drawing(self, rel_id, blocks):
        from docx.oxml.parser import parse_xml
        if rel_id not in self.drawings:
            self.drawings.add(rel_id)
            blocks.append(parse_xml(self.part.related_parts[rel_id].blob))


def _headers_or_footers(doc, kind, hiding):
    """Lines of every header (or footer) that Word shows. A file can also hold
    ones that are switched off."""
    even_too = _is_on(doc.settings.element.find(_W + 'evenAndOddHeaders'))
    in_use, shown = {}, {}   # a section without its own uses the one before
    for section in doc.element.body.iter(_W + 'sectPr'):
        if section.getparent().tag == _W + 'sectPrChange':
            continue
        for ref in section.findall(f'{_W}{kind}Reference'):
            in_use[ref.get(_W + 'type')] = ref.get(_R + 'id')
        first_too = _is_on(section.find(_W + 'titlePg'))
        for name, wanted in (('first', first_too), ('default', True), ('even', even_too)):
            if wanted and name in in_use:
                shown[in_use[name]] = True
    lines = []
    for rel_id in shown:
        part = doc.part.related_parts[rel_id]
        lines += _Part(part, hiding).lines(part.element)
    return dict.fromkeys(lines)   # the first page's often repeats the others'


def _notes(doc, hiding):
    """Lines of the footnotes and endnotes the page points to. Word can keep
    one after its number is deleted."""
    from docx.oxml.parser import parse_xml
    for kind in ('footnote', 'endnote'):
        shown = {ref.get(_W + 'id') for ref in doc.element.body.iter(f'{_W}{kind}Reference')
                 if next(ref.iterancestors(_W + 'del', _W + 'moveFrom'), None) is None}
        for rel in doc.part.rels.values():
            if shown and rel.reltype.endswith(f'/{kind}s'):
                part = _Part(rel.target_part, hiding)
                for note in parse_xml(rel.target_part.blob):
                    if note.get(_W + 'id') in shown:
                        yield from part.lines(note)


def read_text(doc):
    """All the text of an open python-docx document, a line for each paragraph
    or table row. Raises CannotReadAll if some of it can't be read. A page with
    no text gives none, whatever its header says: it is probably a scan."""
    hiding = _hiding_styles(doc)
    page, tables = _Part(doc.part, hiding), []
    lines = page.lines(doc.element.body, tables)
    for table in tables:
        page._read(table, lines)
    if not any(line.strip() for line in lines):
        return ''
    lines = [*_headers_or_footers(doc, 'header', hiding), *lines, *_notes(doc, hiding),
             *_headers_or_footers(doc, 'footer', hiding)]
    return _BREAK_BETWEEN_WORDS.sub('\n', '\n'.join(line for line in lines if line.strip()))
