"""Every place Word can keep the text of a CV is read once (backend/docx_text.py),
and a CV that python-docx already read in full gives the same text as before.

The files are made up here, in the form Word saves them.
"""
import io
import random
import re
import unittest
from contextlib import redirect_stdout
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_BREAK
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from docx.oxml.ns import nsmap

from backend import docx_text, resume_parser
from backend.keyword_engine import TECHNICAL_SKILLS, extract_keywords_from_text
from backend.upload_reader import read_upload
from tests.test_uploads_stay_in_memory import product

SPACES = {
    **nsmap, 'mc': 'http://schemas.openxmlformats.org/markup-compatibility/2006',
    'wps': 'http://schemas.microsoft.com/office/word/2010/wordprocessingShape',
    'w14': 'http://schemas.microsoft.com/office/word/2010/wordml',
    'v': 'urn:schemas-microsoft-com:vml', 'o': 'urn:schemas-microsoft-com:office:office',
    'm': 'http://schemas.openxmlformats.org/officeDocument/2006/math',
    'c15': 'http://schemas.microsoft.com/office/drawing/2012/chart',
    'cx': 'http://schemas.microsoft.com/office/drawing/2014/chartex',
    'c': 'http://schemas.openxmlformats.org/drawingml/2006/chart',
    'dgm': 'http://schemas.openxmlformats.org/drawingml/2006/diagram'}
XMLNS = ' '.join(f'xmlns:{prefix}="{uri}"' for prefix, uri in SPACES.items())
CANNOT_READ = 'Could not read that DOCX. Please try a different file or paste your CV text.'
EMPTY = 'The DOCX file appears to be empty. Try pasting your CV text directly.'


def run(text):
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def para(*inside):
    return f'<w:p>{"".join(inside)}</w:p>'


def hidden(text, settings='<w:vanish/>'):
    return f'<w:r><w:rPr>{settings}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def text_box(*blocks, only=None):
    """A run holding a text box, saved in both of Word's forms unless `only` one."""
    content = f'<w:txbxContent>{"".join(blocks)}</w:txbxContent>'
    new = ('<w:drawing><wp:anchor><a:graphic><a:graphicData><wps:wsp><wps:txbx>'
           f'{content}</wps:txbx></wps:wsp></a:graphicData></a:graphic></wp:anchor></w:drawing>')
    old = f'<w:pict><v:shape><v:textbox>{content}</v:textbox></v:shape></w:pict>'
    if only:
        return f'<w:r>{new if only == "new" else old}</w:r>'
    return ('<w:r><mc:AlternateContent><mc:Choice Requires="wps">' + new +
            f'</mc:Choice><mc:Fallback>{old}</mc:Fallback></mc:AlternateContent></w:r>')


def field(*inside, settings=''):
    return f'<w:sdt><w:sdtPr>{settings}</w:sdtPr><w:sdtContent>{"".join(inside)}</w:sdtContent></w:sdt>'


def cell(*blocks, settings=''):
    return f'<w:tc><w:tcPr>{settings}</w:tcPr>{"".join(blocks)}</w:tc>'


def row(*cells, settings=''):
    return f'<w:tr><w:trPr>{settings}</w:trPr>{"".join(cells)}</w:tr>'


def table(*rows):
    return f'<w:tbl><w:tblPr/><w:tblGrid/>{"".join(rows)}</w:tbl>'


def xml(text):
    return parse_xml(f'<w:body {XMLNS}>{text}</w:body>')


def document(*body):
    doc = Document()
    for element in list(xml(''.join(body))):
        doc.element.body.insert(len(doc.element.body) - 1, element)   # before the page settings
    return doc


def add_part(doc, name, content, reltype):
    """Add a part to the file; its relationship id."""
    root = content.split('>', 1)[0].split()[0]
    content = content.replace(root, f'{root} {XMLNS}', 1)
    return doc.part.relate_to(Part(PackURI(f'/word/{name}'), 'application/xml', content.encode(), doc.part.package), reltype)


def saved(doc):
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def read(doc):
    """(text, error) as an upload, so under the reading limits."""
    with redirect_stdout(io.StringIO()):
        result = read_upload(saved(doc), 'docx')
    return result['text'], result['error']


class EveryPlaceTests(unittest.TestCase):
    def assertReads(self, doc, *lines):
        self.assertEqual(read(doc), ('\n'.join(lines), None))

    def test_text_boxes_are_read_once(self):
        for only in (None, 'new', 'old'):
            with self.subTest(saved_as=only or 'both'):
                self.assertReads(
                    document(para(run('Jane Sample'), text_box(para(run('Skills')), para(run('Kubernetes')), only=only)),
                             para(run('Led a team'))),
                    'Jane Sample', 'Skills', 'Kubernetes', 'Led a team')

    def test_a_text_box_can_hold_a_table_and_another_text_box(self):
        inner = text_box(para(run('Docker')))
        self.assertReads(
            document(para(text_box(table(row(cell(para(run('Python'))), cell(para(run('SQL'))))), para(inner)))),
            'Python | SQL', 'Docker')

    def test_the_old_form_is_read_if_the_new_one_has_no_text(self):
        old = f'<mc:Fallback><w:pict>{"<w:txbxContent>" + para(run("Terraform")) + "</w:txbxContent>"}</w:pict></mc:Fallback>'
        self.assertReads(document(para('<w:r><mc:AlternateContent><mc:Choice Requires="x"><w:drawing/></mc:Choice>'
                                       + old + '</mc:AlternateContent></w:r>')), 'Terraform')

    def test_fill_in_fields(self):
        self.assertReads(
            document(field(para(run('Profile'))),
                     para(run('Knows '), field(run('Kubernetes')), run(' well')),
                     field(field(para(run('Nested field')))),
                     field(table(row(cell(para(run('Whole table')))))),
                     table(field(row(field(cell(para(run('Python')))), cell(field(para(run('SQL')))))))),
            'Profile', 'Knows Kubernetes well', 'Nested field', 'Whole table', 'Python | SQL')

    def test_a_field_nobody_filled_in_is_left_out(self):
        self.assertReads(
            document(para(run('Skills: '), field(run('Python'), settings='<w:showingPlcHdr w:val="0"/>')),
                     field(para(run('List your leadership skills')), settings='<w:showingPlcHdr/>')),
            'Skills: Python')

    def test_a_heading_left_as_the_template_wrote_it_is_read(self):
        def prompt(text):
            return field(para(run(text)), settings='<w:temporary/><w:showingPlcHdr/>')
        self.assertReads(
            document(prompt('Experience'), prompt('Work History:'), prompt('Skills &amp; Abilities'),
                     prompt('TECHNICAL SKILLS'), prompt('IT skills/qualifications'), prompt('Volunteer Experience'),
                     prompt('Leadership'), prompt('List your leadership skills'), prompt('Experience with Python')),
            'Experience', 'Work History:', 'Skills & Abilities', 'TECHNICAL SKILLS', 'IT skills/qualifications',
            'Volunteer Experience')

    def test_no_heading_we_keep_is_a_skill(self):
        words = ' '.join(sorted(docx_text._HEADING_WORDS))
        for text in (words, *words.split()):
            self.assertFalse(any(extract_keywords_from_text(text).values()), text)

    def test_text_word_hides_is_left_out_everywhere(self):
        doc = document(para(run('Led a team'), hidden(' Kubernetes')),
                       para(run('Skills'), text_box(para(run('Python'), hidden(' Terraform')))),
                       field(para(hidden('Docker'))),
                       table(row(cell(para(hidden('Perl')), table(row(cell(para(hidden('Ruby')))))), cell(para(run('SQL'))))),
                       para('<m:oMath><m:r><w:rPr><w:vanish/></w:rPr><m:t>x=1</m:t></m:r></m:oMath>'))
        doc.sections[0].header._element.append(xml(para(hidden('Fortran')))[0])
        doc.sections[0].footer._element.append(xml(para(hidden('COBOL')))[0])
        self.assertReads(doc, 'Led a team', 'Skills', 'Python', 'SQL')

    def test_text_hidden_by_its_style(self):
        def styled(style, *inside, mark=''):
            return para(f'<w:pPr><w:pStyle w:val="{style}"/>{mark}</w:pPr>', *inside)
        shown = '<w:vanish w:val="0"/>'
        by_text = '<w:rStyle w:val="HiddenText"/>'
        doc = document(para(hidden('Text style', by_text)), styled('HiddenLine', run('Paragraph style')),
                       styled('OnHidden', run('Based on it')),
                       para(hidden('Own setting', by_text + shown)), styled('HiddenLine', hidden('Own setting too', shown)),
                       styled('ShownAgain', run('Style says shown')),
                       styled('HiddenLine', hidden('Both styles', by_text)),   # Word shows this, and so does LibreOffice
                       styled('Loop', run('Styles based on each other')))
        for name, kind, settings, based_on in (
                ('HiddenText', 'character', '<w:vanish/>', ''), ('HiddenLine', 'paragraph', '<w:vanish/>', ''),
                ('OnHidden', 'paragraph', '', 'HiddenLine'), ('ShownAgain', 'paragraph', shown, 'HiddenLine'),
                ('Loop', 'paragraph', '', 'Loop2'), ('Loop2', 'paragraph', '', 'Loop')):
            doc.styles.element.append(xml(f'<w:style w:type="{kind}" w:styleId="{name}"><w:basedOn w:val="{based_on}"/>'
                                          f'<w:rPr>{settings}</w:rPr></w:style>')[0])
        self.assertReads(doc, 'Own setting', 'Own setting too', 'Style says shown', 'Both styles', 'Styles based on each other')
        # The style of a paragraph that names none.
        doc = document(para(run('Hidden')), para(hidden('Shown', shown)))
        doc.styles['Normal'].element.get_or_add_rPr().append(xml('<w:vanish/>')[0])
        doc.sections[0].header.paragraphs[0].add_run('Hidden header')
        add_part(doc, 'footnotes.xml', '<w:footnotes>' + para(run('Hidden note')) + '</w:footnotes>', RT.FOOTNOTES)
        for style in ('Header', 'Footer'):   # these are based on it
            self.assertIn(style, docx_text._hiding_styles(doc))
        self.assertReads(doc, 'Shown')

    def test_text_that_may_be_visible_is_never_taken_as_hidden(self):
        self.assertReads(
            document(para('<w:pPr><w:rPr><w:vanish/></w:rPr></w:pPr>', run('Only the line end is hidden')),
                     para(hidden('White, perhaps on a dark block', '<w:color w:val="FFFFFF"/>')),
                     para(hidden('Tiny', '<w:sz w:val="2"/>')), para(hidden('Hidden on the web only', '<w:webHidden/>')),
                     para(hidden('Switched off', '<w:vanish w:val="false"/>')),
                     para(hidden('Was hidden', '<w:rPrChange><w:rPr><w:vanish/></w:rPr></w:rPrChange>')),
                     para('<w:r><w:rPr><w:vanish/></w:rPr>' + text_box(para(run('Box placed in hidden text')))[len('<w:r>'):])),
            'Only the line end is hidden', 'White, perhaps on a dark block', 'Tiny', 'Hidden on the web only',
            'Switched off', 'Was hidden', 'Box placed in hidden text')

    def test_a_page_with_no_text_is_empty_whatever_its_header_says(self):
        for on_page in (para(), para('<w:r><w:drawing><a:blip r:embed="rId9"/></w:drawing></w:r>'), para(hidden('Python'))):
            doc = document(on_page)
            doc.sections[0].header.paragraphs[0].text = 'Jane Sample Python'
            doc.sections[0].footer.paragraphs[0].text = 'Page 1 of 1'
            self.assertEqual(read(doc), (None, EMPTY))
            doc.element.body.insert(0, xml(para(text_box(para(run('Led a team')))))[0])
            self.assertReads(doc, 'Jane Sample Python', 'Led a team', 'Page 1 of 1')

    def test_tables_inside_tables(self):
        inner = table(row(cell(para(run('Kubernetes'))), cell(para(run('Terraform')))))
        self.assertReads(document(table(row(cell(para(run('Skills')), inner, para()), cell(para(run('Experience')))))),
                         'Skills', 'Kubernetes | Terraform | Experience')

    def test_text_hidden_under_a_merged_cell_is_left_out(self):
        below = '<w:vMerge/>'
        self.assertReads(
            document(table(row(cell(para(run('Skills')), settings='<w:vMerge w:val="restart"/>'), cell(para(run('Python')))),
                           row(cell(para(run('Hidden')), settings=below), cell(para(run('SQL')))))),
            'Skills | Python', 'SQL')
        self.assertReads(   # and with each row in a field
            document(table(field(row(cell(para(run('Skills')), settings='<w:vMerge w:val="restart"/>'), cell(para(run('Python'))))),
                           field(row(cell(para(run('Hidden')), settings=below), cell(table(row(cell(para(run('SQL'))))), para()))))),
            'Skills | Python', 'SQL')
        # Nothing is above the top row, so Word shows it.
        self.assertReads(document(table(row(cell(para(run('Shown')), settings=below)))), 'Shown')

    def test_tracked_changes_read_as_if_accepted(self):
        deleted = '<w:del><w:r><w:delText>COBOL</w:delText></w:r></w:del>'
        self.assertReads(
            document(para(run('Knows '), f'<w:ins>{run("Kubernetes")}</w:ins>', deleted,
                          f'<w:ins><w:del>{run("Fortran")}</w:del></w:ins>'),
                     para(f'<w:moveFrom>{run("Moved line")}</w:moveFrom>'),
                     para(f'<w:moveTo>{run("Moved line")}</w:moveTo>'),
                     para(f'<w:del>{text_box(para(run("Pascal")))}</w:del>'),
                     table(row(cell(para(run('Perl'))), settings='<w:del/>'),
                           row(cell(para(f'<w:ins>{run("Docker")}</w:ins>'))))),
            'Knows Kubernetes', 'Moved line', 'Docker')

    def test_links_inside_other_things(self):
        self.assertReads(
            document(para('<w:fldSimple w:instr="AUTHOR">' + run('Jane') + '</w:fldSimple>',
                          '<w:hyperlink><w:ins>' + run(' Sample') + '</w:ins></w:hyperlink>'),
                     para('<w:r><w:instrText>HYPERLINK "http://example.com"</w:instrText></w:r>', run('Portfolio'))),
            'Jane Sample', 'Portfolio')

    def test_a_wrapper_nobody_has_heard_of_is_read(self):
        self.assertReads(document('<w:something>' + para('<w:other>' + run('Kubernetes') + '</w:other>') + '</w:something>'),
                         'Kubernetes')

    def test_words_that_are_not_ordinary_text(self):
        self.assertReads(
            document(para(run('Applied machine '), '<w:r><w:pict><v:shapetype><v:textpath on="t"/></v:shapetype>'
                          '<v:shape><v:textpath string="Jane Sample"/></v:shape></w:pict></w:r>', run('learning')),
                     para('<w:r><w:ruby><w:rt>' + run('かんじ') + '</w:rt><w:rubyBase>' + run('漢字') +
                          '</w:rubyBase></w:ruby></w:r>'),
                     para('<m:oMath><m:r><m:t>x=1</m:t></m:r></m:oMath>')),
            'Applied machine learning', 'Jane Sample', '漢字', 'x=1')

    # What Word can put between two pieces of text in one line, and shows as a gap or as nothing.
    BREAKS = ('<w:r><w:br w:type="page"/></w:r>', '<w:r><w:br w:type="column"/></w:r>',
              '<w:r><w:br w:type="column"/><w:br w:type="page"/></w:r>',
              '<w:r><w:footnoteReference w:id="1"/><w:br w:type="page"/></w:r>', '<w:r><w:br w:type="page"/><w:endnoteReference w:id="1"/></w:r>',
              '<w:r><w:object/><w:br w:type="column"/><w:object/><w:br w:type="page"/><w:object/></w:r>')
    ICON = '<w:drawing><wp:{0}><a:graphic><a:graphicData><wps:wsp/></a:graphicData></a:graphic></wp:{0}></w:drawing>'
    # The two forms can place it differently: LibreOffice gives the old one of an icon in the line a place on the page.
    ICON_IN_BOTH_FORMS = ('<w:r><mc:AlternateContent><mc:Choice Requires="wps">' + ICON + '</mc:Choice><mc:Fallback><w:pict>'
                          '<v:rect style="{1}width:9pt"/></w:pict></mc:Fallback></mc:AlternateContent></w:r>')
    INLINE_BOX_OLD_TEXT = (ICON_IN_BOTH_FORMS.format('inline', 'position:absolute;')
                           .replace('width:9pt"/>', '"><v:textbox><w:txbxContent>' + para(run('Aside')) + '</w:txbxContent></v:textbox></v:rect>'))
    GAPS = ('<w:r><w:sym w:font="Wingdings" w:char="F0A7"/></w:r>',
            '<w:r><w:drawing><wp:inline><a:graphic/></wp:inline></w:drawing></w:r>',
            '<w:r><w:object><o:OLEObject Type="Embed" DrawAspect="Icon" ProgID="Package"/></w:object></w:r>',
            '<w:r><w:pict><v:shape style="width:9pt"><v:imagedata/></v:shape></w:pict></w:r>', ICON_IN_BOTH_FORMS.format('inline', ''),
            ICON_IN_BOTH_FORMS.format('inline', 'position:absolute;'),
            INLINE_BOX_OLD_TEXT,
            field(run('Click to add a skill'), settings='<w:showingPlcHdr/>'),
            '<w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:name w:val="Tick"/><w:checkBox/></w:ffData></w:fldChar></w:r>')
    NOTHING = ('', '<w:r><w:lastRenderedPageBreak/></w:r>', '<w:r><w:softHyphen/></w:r>', '<w:proofErr w:type="spellStart"/>',
               '<w:bookmarkStart w:id="1" w:name="a"/>', '<w14:conflictDel>' + run(' old ') + '</w14:conflictDel>',
               '<w:r><w:fldChar w:fldCharType="begin"><w:fldData>AAAA</w:fldData></w:fldChar></w:r>',
               '<w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:name w:val="Skill"/><w:textInput><w:default w:val="old"/></w:textInput>'
               '</w:ffData></w:fldChar></w:r>', '<w:del>' + run(' old ') + '</w:del>', hidden(' old '),
               '<w:r><w:rPr><w:vanish/></w:rPr><w:br w:type="page"/></w:r>',
               text_box('<w:p><w:r><w:t>Aside</w:t></w:r></w:p>'), '<w:r><w:drawing><wp:anchor><a:graphic/></wp:anchor></w:drawing></w:r>',
               '<w:r><w:pict><v:shape style="position:absolute;width:9pt"><v:imagedata/></v:shape></w:pict></w:r>',
               '<w:r><w:object><v:shape style="position:absolute"/><o:OLEObject Type="Embed" DrawAspect="Icon" ProgID="Package"/></w:object></w:r>',
               ICON_IN_BOTH_FORMS.format('anchor', 'position:absolute;'), ICON_IN_BOTH_FORMS.format('anchor', ''),
               '<w:r><w:pict><!-- drawn --><v:shape style="position:absolute"/></w:pict></w:r>')

    def read_lines(self, blocks):
        text, error = resume_parser.extract_text_from_docx(io.BytesIO(saved(document(*blocks))))
        self.assertIsNone(error)
        return [line for line in text.split('\n') if line not in ('', 'Aside')]

    def test_no_skill_is_split_or_joined_to_another_in_a_line(self):
        skills = sorted(TECHNICAL_SKILLS)
        two_words = [skill.split(' ', 1) for skill in skills if ' ' in skill]
        pairs = list(zip(skills, skills[1:]))
        for between in self.BREAKS + self.GAPS + self.NOTHING:
            for before, after in ((' ', ''), ('', ' '), (' ', ' '), ('', '')):
                if between in self.NOTHING and not before + after:   # one word, saved in two pieces
                    parts = [(skill[:2], skill[2:]) for skill in skills if ' ' not in skill[1:3]]
                    expected = [a + b for a, b in parts]
                else:
                    # Nobody leaves the space out of "machine learning" to put a break there.
                    new_line = between in self.BREAKS and not before + after
                    parts = pairs if new_line else two_words + pairs
                    expected = [word for pair in parts for word in pair] if new_line else [f'{a} {b}' for a, b in parts]
                blocks = [para(run(escape(a) + before), between, run(after + escape(b))) for a, b in parts]
                self.assertEqual(self.read_lines(blocks), expected, (between, before, after))

    # Every element that the Word format (ISO/IEC 29500-4, wml.xsd) lets a paragraph or a run hold.
    IN_A_PARAGRAPH = """bdo bookmarkEnd bookmarkStart commentRangeEnd commentRangeStart customXml customXmlDelRangeEnd
        customXmlDelRangeStart customXmlInsRangeEnd customXmlInsRangeStart customXmlMoveFromRangeEnd customXmlMoveFromRangeStart
        customXmlMoveToRangeEnd customXmlMoveToRangeStart del dir fldSimple hyperlink ins moveFrom moveFromRangeEnd
        moveFromRangeStart moveTo moveToRangeEnd moveToRangeStart pPr permEnd permStart proofErr r sdt smartTag subDoc""".split()
    IN_A_RUN = """annotationRef br commentReference contentPart continuationSeparator cr dayLong dayShort delInstrText delText
        drawing endnoteRef endnoteReference fldChar footnoteRef footnoteReference instrText lastRenderedPageBreak monthLong
        monthShort noBreakHyphen object pgNum pict ptab rPr ruby separator softHyphen sym t tab yearLong yearShort""".split()
    # The ones that take up room on the page.
    SEEN = """br contentPart continuationSeparator cr dayLong dayShort endnoteRef endnoteReference footnoteRef footnoteReference
        monthLong monthShort object pgNum pict ptab separator sym tab yearLong yearShort""".split()

    def test_every_element_word_allows_between_two_words(self):
        for name in self.IN_A_PARAGRAPH + self.IN_A_RUN:
            element = f'<w:{name}/>' if name in self.IN_A_PARAGRAPH else f'<w:r><w:{name}/></w:r>'
            doc = document(para(run('Java'), element, run('Script')))
            with self.subTest(name):
                if name == 'subDoc':
                    self.assertIsNotNone(resume_parser.extract_text_from_docx(io.BytesIO(saved(doc)))[1])
                    continue
                text = resume_parser.extract_text_from_docx(io.BytesIO(saved(doc)))[0]
                self.assertEqual(text.split(), ['Java-Script'] if name == 'noBreakHyphen' else
                                 ['Java', 'Script'] if name in self.SEEN else ['JavaScript'])

    def test_a_wrapper_inside_a_word_leaves_it_whole(self):
        for name in ('w:hyperlink', 'w:ins', 'w:moveTo', 'w:smartTag', 'w:customXml', 'w:fldSimple', 'w:dir', 'w:bdo', 'w14:conflictIns'):
            self.assertEqual(self.read_lines([para(run('Java'), f'<{name}>{run("Script")}</{name}>')]), ['JavaScript'], name)
        self.assertEqual(self.read_lines([para(run('Java'), field(run('Script')))]), ['JavaScript'])
        ruby = f'<w:r><w:ruby><w:rubyPr/><w:rt>{run("aid")}</w:rt><w:rubyBase>{run("Script")}</w:rubyBase></w:ruby></w:r>'
        self.assertEqual(self.read_lines([para(run('Java'), ruby)]), ['JavaScript'])

    def test_an_element_nobody_has_thought_of_sets_words_apart(self):
        inside = ('<{0}/>', '<w:r><{0}/></w:r>', '<w:r><w:drawing><{0}/></w:drawing></w:r>', '<w:ins><{0}/></w:ins>',
                  '<w:hyperlink><w:r><{0}/></w:r></w:hyperlink>', field('<w:r><{0}/></w:r>'), '<w:r><{0}><a:graphic/></{0}></w:r>',
                  '<w:r><mc:AlternateContent><mc:Choice Requires="new"><{0}/></mc:Choice></mc:AlternateContent></w:r>',
                  '<m:oMath><m:r><{0}/></m:r></m:oMath>')
        for name in ('w:new', 'wp:new', 'wps:new', 'a:new', 'v:new', 'o:new', 'm:new', 'c15:new'):
            for element in inside:
                self.assertEqual(self.read_lines([para(run('Java'), element.format(name), run('Script'))]), ['Java Script'],
                                 (name, element))
        shape = '<a:p><a:r><a:t>Java</a:t></a:r><a:r><a:t>Script</a:t></a:r></a:p>'
        drawn = f'<w:r><w:drawing><wp:inline>{shape}</wp:inline></w:drawing></w:r>'
        self.assertEqual(self.read_lines([para(run('Led'), drawn)]), ['Led', 'JavaScript'])
        for name in ('w:new', 'v:new', 'wp:anchor'):   # with the second word in it
            wrapped = f'<{name}>{run("Script")}</{name}>'
            self.assertEqual(self.read_lines([para(run('Java'), wrapped, run('Go'))]), ['Java Script Go'], name)

    def test_only_raised_and_lowered_text_in_an_equation_joins(self):
        e, sup, sub, num, den, deg = (f'<m:{name}><m:r><m:t>{{}}</m:t></m:r></m:{name}>'.format for name in ('e', 'sup', 'sub', 'num', 'den', 'deg'))
        for equation, expected in (
                (f'<m:sSup><m:sSupPr/>{e("R")}{sup("2")}</m:sSup>', 'fit R2 of'), (f'<m:sSub>{e("R")}{sub("t")}</m:sSub>', 'fit Rt of'),
                *((f'<m:sSup><m:e><m:{name}>{e("R")}</m:{name}></m:e>{sup("2")}</m:sSup>', 'fit R2 of')
                  for name in ('acc', 'bar', 'box', 'borderBox', 'groupChr', 'phant')),
                *((f'<m:r><m:t>R</m:t></m:r><m:{name}><m:{name}Pr><m:ctrlPr/></m:{name}Pr>{e("x")}</m:{name}>', 'fit Rx of')
                  for name in ('acc', 'bar', 'box', 'borderBox', 'groupChr', 'phant')),
                *((f'<m:sSub>{e("R")}<m:sub>{inside}</m:sub></m:sSub>', 'fit Rx of') for inside in (
                    f'<m:bar><m:barPr><m:pos m:val="top"/><m:ctrlPr/></m:barPr>{e("x")}</m:bar>',
                    f'<m:acc><m:accPr><m:chr m:val="̂"/></m:accPr>{e("x")}</m:acc>', f'<m:d><m:dPr/>{e("x")}</m:d>')),
                *((f'<m:{name}><m:{name}Pr/>{e("R")}<m:lim><m:r><m:t>x</m:t></m:r></m:lim></m:{name}>', 'fit Rx of') for name in ('limLow', 'limUpp')),
                (f'<m:sPre><m:sPrePr/>{sub("1")}{sup("2")}{e("R")}</m:sPre>', 'fit 12R of'),
                *((f'<m:{name}><m:e><m:f>{num("SQL")}{den("Go")}</m:f></m:e></m:{name}>', 'fit SQL Go of') for name in ('box', 'borderBox', 'bar')),
                (f'<m:sSub>{e("R")}<m:sub><m:f>{num("1")}{den("2")}</m:f></m:sub></m:sSub>', 'fit R1 2 of'),
                (f'<m:sSup><m:e><m:d>{e("R")}</m:d></m:e>{sup("2")}</m:sSup>', 'fit R2 of'),
                (f'<m:sSubSup>{e("R")}{sub("t")}{sup("2")}</m:sSubSup>', 'fit Rt2 of'), (f'<m:f>{num("SQL")}{den("Go")}</m:f>', 'fit SQL Go of'),
                (f'<m:eqArr>{e("SQL")}{e("Go")}</m:eqArr>', 'fit SQL Go of'), (f'<m:d>{e("SQL")}{e("Go")}</m:d>', 'fit SQL Go of'),
                (f'<m:m><m:mr>{e("SQL")}{e("Go")}</m:mr></m:m>', 'fit SQL Go of'), (f'<m:rad>{deg("SQL")}{e("Go")}</m:rad>', 'fit SQL Go of')):
            self.assertEqual(self.read_lines([para(run('fit '), f'<m:oMath>{equation}</m:oMath>', run(' of'))]), [expected])
        # The equation may hold only the raised 2.
        self.assertEqual(self.read_lines([para(run('fit R'), f'<m:oMath><m:sSup><m:e/>{sup("2")}</m:sSup></m:oMath>')]), ['fit R2'])

    def test_a_break_after_a_sentence_or_before_a_bullet_starts_a_line(self):
        for between in self.BREAKS:
            for before, after in ((' ', ''), ('', ' '), (' ', ' ')):
                for text in ('Led a team.', 'Ready to start!'):
                    lines = self.read_lines([para(run(text + before), between, run(after + 'BA History, Leeds'))])
                    self.assertEqual(lines, [text, 'BA History, Leeds'], (between, before, after))
                for bullet in ('• Docker', '▪Docker'):
                    self.assertEqual(self.read_lines([para(run('Python' + before), between, run(after + bullet))]), ['Python', bullet])
                # A new line here would give a degree or a skill the CV doesn't claim.
                for text, rest in (('MSc Social Work', '– in progress'), ('I have not yet used:', 'Docker'), ('Dr.', 'Ma Li')):
                    self.assertEqual(self.read_lines([para(run(text + before), between, run(after + rest))]), [f'{text} {rest}'])

    def test_a_gap_at_either_end_of_a_line_adds_nothing(self):
        for gap in self.BREAKS:   # nor an empty line
            doc = document(para(run('Led')), para(gap, run('a team.')), para(run('Python'), gap), para(gap, run('Go')))
            self.assertReads(doc, 'Led', 'a team.', 'Python', 'Go')
            self.assertNotIn('\n\n', resume_parser.extract_text_from_docx(io.BytesIO(saved(doc)))[0])
        for gap in self.BREAKS + self.GAPS:
            for inside in ((gap, run('Python')), (run('Python'), gap), (run('Python '), gap, run(', SQL')), (gap,)):
                text = ''.join(self.read_lines([para(*inside), para(run('Led'))]))
                self.assertIn(text, ('PythonLed', 'Python , SQLLed', 'Led'), gap)

    def test_no_skill_is_joined_to_another_on_its_own_line(self):
        skills = sorted(TECHNICAL_SKILLS)
        a_name = '<c:ser><c:tx><c:v>{}</c:v></c:tx></c:ser>'.format
        a_cell_name = '<c:ser><c:tx><c:strRef><c:strCache><c:pt idx="0"><c:v>{}</c:v></c:pt></c:strCache></c:strRef></c:tx></c:ser>'.format
        a_label = '<c:cat><c:strLit><c:pt idx="0"><c:v>{}</c:v></c:pt></c:strLit></c:cat>'.format
        a_title = '<c:title><c:tx><c:rich><a:p><a:r><a:t>{}</a:t></a:r></a:p></c:rich></c:tx></c:title>'.format

        def chart(piece):
            doc = document()
            part = add_part(doc, 'charts/chart1.xml', '<c:chartSpace><c:chart>' + ''.join(piece(escape(s)) for s in skills)
                            + '</c:chart></c:chartSpace>', RT.CHART)
            doc.element.body.insert(0, xml(para(run('Led'), f'<w:r><w:drawing><c:chart r:id="{part}"/></w:drawing></w:r>'))[0])
            return doc

        def each(piece):
            return document(*(piece(run(escape(skill))) for skill in skills))
        docs = {
            'lines': document(para(*(run(escape(skill)) + '<w:r><w:br/></w:r>' for skill in skills))),
            'paragraphs': each(para), 'rows': each(lambda r: table(row(cell(para(r))))),
            'cells': document(table(row(*(cell(para(run(escape(skill)))) for skill in skills)))),
            'lines in a cell': document(table(row(cell(*(para(run(escape(skill))) for skill in skills))))),
            'text boxes': document(para(run('Led'), *(text_box(para(run(escape(skill)))) for skill in skills))),
            'tables in a cell': document(table(row(cell(*(table(row(cell(para(run(escape(s)))))) for s in skills))))),
            'typed names': chart(a_name), 'names from cells': chart(a_cell_name), 'labels': chart(a_label), 'titles': chart(a_title)}
        for name, doc in docs.items():
            text, error = resume_parser.extract_text_from_docx(io.BytesIO(saved(doc)))
            self.assertEqual(([s for s in re.split(r'\n| \| ', text) if s and s != 'Led'], error), (skills, None), name)

    def test_names_switched_off_with_a_charts_filter_are_left_out(self):
        name = '<c:ser><c:tx><c:v>{}</c:v></c:tx></c:ser>'.format
        for kind in ('BarSeries', 'LineSeries', 'PieSeries', 'AreaSeries', 'RadarSeries', 'ScatterSeries', 'SeriesTitle', 'CategoryTitle'):
            doc = document()
            part = add_part(doc, 'charts/chart1.xml', '<c:chartSpace><c:chart>' + name('Python') + '<c:extLst><c:ext><c15:filtered'
                            + kind + '>' + name('Kubernetes') + f'</c15:filtered{kind}></c:ext><c:ext><c15:datalabelsRange><c15:dlblRangeCache>'
                            '<c:pt idx="0"><c:v>Expert</c:v></c:pt></c15:dlblRangeCache></c15:datalabelsRange></c:ext></c:extLst>'
                            '</c:chart></c:chartSpace>', RT.CHART)
            doc.element.body.insert(0, xml(para(f'<w:r><w:drawing><c:chart r:id="{part}"/></w:drawing></w:r>'))[0])
            self.assertReads(doc, 'Python', 'Expert')

    def test_smartart_and_charts(self):
        doc = document()
        point = '<dgm:pt><dgm:t><a:p><a:r><a:t>{}</a:t></a:r></a:p></dgm:t></dgm:pt>'
        smart = add_part(doc, 'diagrams/data1.xml', '<dgm:dataModel><dgm:ptLst>' + point.format('Kubernetes')
                         + point.format('Terraform') + '</dgm:ptLst></dgm:dataModel>', RT.DIAGRAM_DATA)
        labels = '<c:cat><c:strRef><c:f>Sheet1!A2</c:f><c:strCache><c:ptCount val="1"/><c:pt idx="0"><c:v>Python</c:v></c:pt></c:strCache></c:strRef></c:cat>'
        numbers = '<c:val><c:numRef><c:numCache><c:pt idx="0"><c:v>90</c:v></c:pt></c:numCache></c:numRef></c:val>'
        series = f'<c:ser>{labels}{numbers}</c:ser>'
        chart = add_part(doc, 'charts/chart1.xml', '<c:chartSpace><c:chart><c:title><a:p><a:r><a:t>Skills</a:t></a:r></a:p></c:title>'
                         + series * 2 + '</c:chart></c:chartSpace>', RT.CHART)
        for element in xml(para(f'<w:r><w:drawing><dgm:relIds r:dm="{smart}"/></w:drawing></w:r>')
                           + para(f'<w:r><w:drawing><c:chart r:id="{chart}"/></w:drawing></w:r>')):
            doc.element.body.insert(len(doc.element.body) - 1, element)
        self.assertReads(doc, 'Kubernetes', 'Terraform', 'Skills', 'Python')
        # On its own in a text box, which holds no other text.
        doc = document()
        smart = add_part(doc, 'diagrams/data1.xml', '<dgm:dataModel>' + point.format('Kubernetes') + '</dgm:dataModel>',
                         RT.DIAGRAM_DATA)
        drawing = f'<w:r><w:drawing><dgm:relIds r:dm="{smart}"/></w:drawing></w:r>'
        doc.element.body.insert(0, xml(para(run('Led a team'), text_box(para(drawing))))[0])
        self.assertReads(doc, 'Led a team', 'Kubernetes')

    def test_a_drop_down_field(self):
        entries = ''.join(f'<w:listEntry w:val="{name}"/>' for name in ('Excel', 'Python'))
        for chosen, skill in (('<w:result w:val="1"/>', 'Python'), ('<w:default w:val="1"/>', 'Python'), ('', 'Excel')):
            with self.subTest(chosen=chosen):
                self.assertReads(document(para(run('Main skill: '), '<w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:ddList>'
                                               + chosen + entries + '</w:ddList></w:ffData></w:fldChar></w:r>')),
                                 f'Main skill: {skill}')

    def test_footnotes(self):
        for kind, reltype in (('footnote', RT.FOOTNOTES), ('endnote', RT.ENDNOTES)):
            number = f'<w:r><w:{kind}Reference w:id="{{}}"/></w:r>'.format
            doc = document(
                para(run('Published two papers'), number(1), f'<w:del>{number(2)}</w:del>', f'<w:moveFrom>{number(4)}</w:moveFrom>',
                     number(5).replace('<w:r>', '<w:r><w:rPr><w:vanish/></w:rPr>')),
                table(row(cell(para(run('Talks'), number(6)))),
                      row(cell(para(run('Old'), number(7))), settings='<w:del w:id="9" w:author="a"/>')),
                para(text_box(para(run('Aside'), number(8))).replace('<w:r>', '<w:r><w:rPr><w:vanish/></w:rPr>', 1)))
            note = f'<w:{kind} w:id="{{}}">{{}}</w:{kind}>'.format
            add_part(doc, f'{kind}s.xml', f'<w:{kind}s><w:{kind} w:type="separator" w:id="0">' + para('<w:r><w:separator/></w:r>')
                     + f'</w:{kind}>' + note(1, para(run('Journal of Kubernetes'))) + note(2, para(run('Deleted')))
                     + note(3, para(run('Nothing points here')))
                     + ''.join(note(n, para(run(f'Note {n}'), hidden(' hidden'))) for n in range(4, 9)) + f'</w:{kind}s>', reltype)
            self.assertReads(doc, 'Published two papers', 'Aside', 'Talks', 'Journal of Kubernetes', 'Note 6', 'Note 8')

    def test_headers_come_first_and_footers_last(self):
        doc = document(para(run('Led a team')), table(row(cell(para(run('Python'))))))
        doc.sections[0].header.paragraphs[0].text = 'Jane Sample'
        doc.sections[0].header._element.append(xml(para(text_box(para(run('jane@example.com')))))[0])
        doc.sections[0].footer.paragraphs[0].text = 'References on request'
        self.assertReads(doc, 'Jane Sample', 'jane@example.com', 'Led a team', 'Python', 'References on request')

    def test_only_headers_word_shows_and_each_once(self):
        doc = document(para(run('Led a team')))
        first = doc.sections[0]
        first.header.paragraphs[0].text = 'Jane Sample'
        first.first_page_header.paragraphs[0].text = 'Jane Sample'
        first.first_page_header.add_paragraph('London')
        first.even_page_header.paragraphs[0].text = 'Old even header'
        self.assertReads(doc, 'Jane Sample', 'Led a team')
        # The second section uses the first one's own first page.
        second = doc.add_section(WD_SECTION.NEW_PAGE)
        second.different_first_page_header_footer = True
        self.assertReads(doc, 'Jane Sample', 'London', 'Led a team')
        doc.settings.odd_and_even_pages_header_footer = True
        self.assertReads(doc, 'Jane Sample', 'Old even header', 'London', 'Led a team')

    def test_a_cv_with_text_we_cannot_read_is_refused(self):
        for what, hidden in {
                'another document': '<w:altChunk r:id="rId1"/>',
                'a linked document': para('<w:subDoc r:id="rId1"/>'),
                'a newer chart': para('<w:r><mc:AlternateContent><mc:Choice><cx:chart/></mc:Choice></mc:AlternateContent></w:r>'),
                **{program: para(f'<w:r><w:object><o:OLEObject DrawAspect="Content" ProgID="{program}"/></w:object></w:r>')
                   for program in ('Excel.Sheet.12', 'Word.Document.12', 'Equation.3')},
                'an object in a text box': para(text_box(para(
                    '<w:r><w:object><o:OLEObject DrawAspect="Content"/></w:object></w:r>'))),
                'a chart that is missing from the file': para('<w:r><w:drawing><c:chart r:id="rId999"/></w:drawing></w:r>'),
        }.items():
            with self.subTest(what):
                self.assertEqual(read(document(para(run('Led a team')), hidden)), (None, CANNOT_READ))

    def test_an_attachment_or_picture_does_not_refuse_the_cv(self):
        for settings in ('DrawAspect="Icon" ProgID="Excel.Sheet.12"',
                         'DrawAspect="Content" ProgID="Package"',   # how Word often saves an attached file
                         'DrawAspect="Content" ProgID="PBrush"', 'DrawAspect="Content" ProgID="Paint.Picture.1"',
                         'DrawAspect="Content" ProgID="StaticDib"', 'DrawAspect="Content" ProgID="Photoshop.Image.7"',
                         'DrawAspect="Content" ProgID="MS_ClipArt_Gallery.5"'):
            with self.subTest(settings):
                self.assertReads(document(para(run('Led a team'), f'<w:r><w:object><o:OLEObject {settings}/></w:object></w:r>')),
                                 'Led a team')

    def test_the_log_never_quotes_the_cv(self):
        log = io.StringIO()
        with redirect_stdout(log):
            read_upload(saved(document(para(run('Secret name')), '<w:altChunk r:id="rId1"/>')), 'docx')
        self.assertIn('CannotReadAll', log.getvalue())
        self.assertNotIn('Secret', log.getvalue())


class ScoreTests(unittest.TestCase):
    JOB = 'Required: Python, Kubernetes and Terraform. You will run our cloud services with a small team.'

    # Enough words to be scanned at all, and none of them a skill the job asks for.
    REST = ('<w:p><w:r><w:t>Looked after the same customers every week, answered their questions by phone, '
            'and wrote a short note for the next shift each evening.</w:t></w:r></w:p>')

    def scan(self, *body):
        product.limiter.enabled = False
        self.addCleanup(setattr, product.limiter, 'enabled', True)
        with redirect_stdout(io.StringIO()):
            reply = product.app.test_client().post('/api/scan', data={
                'job_description': self.JOB, 'resume_file': (io.BytesIO(saved(document(*body, self.REST))), 'cv.docx')})
        return reply.status_code, reply.get_json()

    def test_skills_in_a_sidebar_count_as_much_as_on_the_page(self):
        cv, skills = para(run('Ran Python services for five years.')), para(run('Kubernetes, Terraform'))
        _, plain = self.scan(cv, skills)
        _, sidebar = self.scan(para(run('Ran Python services for five years.'), text_box(skills)))
        self.assertIn('kubernetes', str(sidebar['matched_keywords']).lower())
        for name in ('match_score', 'matched_keywords', 'missing_keywords', 'ats_formatting'):
            self.assertEqual(sidebar[name], plain[name], name)

    def test_a_break_inside_a_skill_changes_nothing(self):
        self.JOB = 'Required: Python and machine learning. You will run our cloud services with a small team.'
        _, plain = self.scan(para(run('Did machine learning in Python for five years.')))
        self.assertIn('machine learning', str(plain['matched_keywords']).lower())
        for before, after in (('machine ', 'learning'), ('machine', ' learning')):
            for kind in ('page', 'column'):
                _, reply = self.scan(para(run('Did ' + before), f'<w:r><w:br w:type="{kind}"/></w:r>',
                                          run(after + ' in Python for five years.')))
                for name in ('match_score', 'matched_keywords', 'missing_keywords'):
                    self.assertEqual(reply[name], plain[name], name)

    def test_skills_either_side_of_a_column_break_both_count(self):
        cv = para(run('Ran services for five years.'))
        _, plain = self.scan(cv, para(run('Kubernetes')), para(run('Terraform')))
        _, reply = self.scan(cv, para(run('Kubernetes'), '<w:r><w:br w:type="column"/></w:r>', run('Terraform')))
        self.assertIn('terraform', str(reply['matched_keywords']).lower())
        for name in ('match_score', 'matched_keywords', 'missing_keywords'):
            self.assertEqual(reply[name], plain[name], name)

    def test_a_hidden_skill_does_not_count(self):
        cv = run('Ran Python services for five years.')
        _, plain = self.scan(para(cv))
        for where in (para(cv, hidden(' Kubernetes')), para(cv, text_box(para(hidden('Kubernetes'))))):
            _, reply = self.scan(where)
            for name in ('match_score', 'matched_keywords', 'missing_keywords'):
                self.assertEqual(reply[name], plain[name], name)

    def test_a_cv_we_cannot_read_in_full_gets_no_score(self):
        status, reply = self.scan(para(run('Ran Python services')), '<w:altChunk r:id="rId1"/>')
        self.assertEqual((status, reply), (400, {'error': CANNOT_READ, 'bad_file': True}))


def as_read_before(doc):
    """How CVs were read until December 2026: python-docx's own paragraphs, then its tables."""
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for tbl in doc.tables:
        seen = set()
        for tr in tbl.rows:
            cells = []
            for tc in tr.cells:
                if tc._tc not in seen:
                    seen.add(tc._tc)
                    if tc.text.strip():
                        cells.append(tc.text.strip())
            if cells:
                parts.append(' | '.join(cells))
    return resume_parser.clean_text('\n'.join(parts))


class SameAsBeforeTests(unittest.TestCase):
    """So their scores can't change: everything after this step only sees the text."""

    WORDS = ['Python', 'led', 'a team', 'SQL', '', ' ', 'café', '简历', 'line\nbreak', 'tab\tbed', '\n', 'Kubernetes  x']

    def make(self, pick):
        doc = Document()
        for _ in range(pick.randint(1, 12)):
            kind = pick.random()
            if kind < 0.6:
                p = doc.add_paragraph(style=pick.choice([None, 'List Bullet', 'Heading 1']))
                for _ in range(pick.randint(0, 4)):
                    p.add_run(pick.choice(self.WORDS)).bold = pick.random() < 0.3
                if pick.random() < 0.2:
                    p._p.append(xml(f'<w:hyperlink r:id="x">{run("my site")}</w:hyperlink>')[0])
                if pick.random() < 0.2:
                    p.add_run().add_break(pick.choice(list(WD_BREAK)[:3]))   # line, page or column
            else:
                rows, columns = pick.randint(1, 4), pick.randint(1, 4)
                tbl = doc.add_table(rows, columns)
                for tr in tbl.rows:
                    for tc in tr.cells:
                        tc.text = pick.choice(self.WORDS)
                        if pick.random() < 0.3:
                            tc.add_paragraph(pick.choice(self.WORDS))
                if pick.random() < 0.5:
                    top, left = pick.randrange(rows), pick.randrange(columns)
                    tbl.cell(top, left).merge(tbl.cell(pick.randrange(top, rows), pick.randrange(left, columns)))
        return doc

    def test_the_same_text_for_files_that_were_read_in_full(self):
        with_text = 0
        for seed in range(100):
            doc = self.make(random.Random(seed))
            expected = as_read_before(doc)
            text, error = resume_parser.extract_text_from_docx(io.BytesIO(saved(doc)))
            self.assertEqual(text, expected or None, f'seed {seed}')
            with_text += bool(expected)
        self.assertGreater(with_text, 80)


if __name__ == '__main__':
    unittest.main()
