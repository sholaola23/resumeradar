"""Text that a PDF keeps outside its pages, such as typed answers, is read once,
and no words are lost next to Hebrew or Arabic ones (backend/pdf_text.py). A CV
that was already read in full gives the same text as before.

The files are made up here.
"""
import io
import json
import random
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from fpdf import FPDF
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject, BooleanObject, ByteStringObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject,
    NullObject, NumberObject, PdfObject, TextStringObject,
)

from backend import pdf_text, resume_parser
from backend.keyword_engine import extract_keywords_from_text
from backend.resume_parser import PDF_UNREADABLE, clean_text
from backend.upload_reader import TOO_HEAVY, read_upload
from tests.test_uploads_stay_in_memory import REPO, product

PAGE = 'Built Python services'
HIDDEN, NOT_ON_SCREEN, PASSWORD = 2, 32, 1 << 13
BOX = (100, 600, 300, 640)


def thing(value):
    """Python values as PDF ones. A string that starts with / is a name."""
    if isinstance(value, PdfObject):
        return value
    if isinstance(value, dict):
        return DictionaryObject({NameObject('/' + key): thing(inner) for key, inner in value.items()})
    if isinstance(value, (list, tuple)):
        return ArrayObject(map(thing, value))
    if isinstance(value, bool):
        return BooleanObject(value)
    if isinstance(value, float):
        return FloatObject(value)
    if isinstance(value, int):
        return NumberObject(value)
    if isinstance(value, str):
        return NameObject(value) if value.startswith('/') else TextStringObject(value)
    return NullObject()


def stream(data, **settings):
    made = DecodedStreamObject()
    made.set_data(data)
    made.update(thing(settings))
    return made


def show(text, x=50, y=750):
    return f'BT /F1 12 Tf {x} {y} Td ({text}) Tj ET '.encode('latin-1')


def field(value=None, **settings):
    """A text box someone typed `value` into."""
    return {'Subtype': '/Widget', 'FT': '/Tx', 'Rect': BOX, 'T': 'FieldName', 'TU': 'FieldTip',
            **({} if value is None else {'V': value}), **settings}


# In this font, a to z are English and A to Z are Hebrew letters.
HEBREW = (b'/CIDInit /ProcSet findresource begin begincmap 1 begincodespacerange <00> <FF> endcodespacerange '
          b'1 beginbfrange <41> <5A> <05D0> endbfrange endcmap end')


def pdf(*pages, root=None, share=()):
    """Each page is (what it draws, its notes and fields). `share` are fields
    that others point to: "#0" stands for the first."""
    writer = PdfWriter()
    shared = [writer._add_object(DictionaryObject()) for _ in share]

    def made(value):
        if isinstance(value, dict) and not isinstance(value, DictionaryObject):
            return thing({key: made(inner) for key, inner in value.items()})
        if isinstance(value, str) and value.startswith('#'):
            return shared[int(value[1:])]
        if isinstance(value, DecodedStreamObject):
            return writer._add_object(value)
        return thing(value)

    for ref, value in zip(shared, share):
        ref.get_object().update(made(value))
    font = {'Type': '/Font', 'Subtype': '/Type1', 'BaseFont': '/Helvetica'}
    fonts = made({'Font': made({'F1': made(font), 'F2': made({**font, 'ToUnicode': stream(HEBREW)})})})
    for drawn, notes in pages:
        page = writer.add_blank_page(600, 800)
        page[NameObject('/Contents')] = writer._add_object(stream(drawn))
        page[NameObject('/Resources')] = fonts
        page[NameObject('/Annots')] = ArrayObject(
            made(note) if isinstance(note, str) else writer._add_object(made(note)) for note in notes)
    writer._root_object.update(thing(root or {}))
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def form(*notes, drawn=show(PAGE), **settings):
    return pdf((drawn, notes), **settings)


def read(content):
    text, error = resume_parser.extract_text_from_pdf(io.BytesIO(content))
    return text.split('\n') if text else text, error


class TypedAnswerTests(unittest.TestCase):
    def assertReads(self, content, *lines):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(read(content), ([PAGE, *lines], None))

    def test_typed_answers_are_read(self):
        for what, (note, lines) in {
                'one line': (field('Kubernetes lead'), ['Kubernetes lead']),
                'several lines, as Acrobat ends them': (field('Docker\rSQL\r\nR'), ['Docker', 'SQL', 'R']),
                'any alphabet': (field('Café 简历'), ['Café 简历']),
                'a long answer': (field(stream('Terraform café'.encode('utf-16'))), ['Terraform café']),
                'a choice': (field('Senior', FT='/Ch'), ['Senior']),
                'a choice kept as a code': (field('s', FT='/Ch', Opt=[['j', 'Junior'], ['s', 'Senior']]), ['Senior']),
                'a choice from plain words': (field('Welsh', FT='/Ch', Opt=['Welsh', 'French']), ['Welsh']),
                'several choices': (field(['w', 'f'], FT='/Ch', Opt=[['w', 'Welsh'], ['f', 'French']]), ['Welsh', 'French']),
                'a choice the person typed': (field('Irish', FT='/Ch', Opt=[['w', 'Welsh']]), ['Irish']),
                'a box drawn from its far corner': (field('SQL', Rect=(300, 640, 100, 600)), ['SQL']),
                'text typed on top of the page': (
                    {'Subtype': '/FreeText', 'Rect': BOX, 'Contents': 'Typed on top'}, ['Typed on top']),
        }.items():
            with self.subTest(what):
                self.assertReads(form(note), *lines)

    def test_a_field_takes_what_it_lacks_from_the_ones_above_it(self):
        self.assertReads(form({'Subtype': '/Widget', 'Rect': BOX, 'V': None, 'Parent': '#0'},
                              share=[{'Parent': '#1', 'V': 'Terraform'}, {'FT': '/Tx', 'V': 'Not this'}]), 'Terraform')

    def test_what_nobody_typed_or_can_see_is_left_out(self):
        for what, note in {
                'an empty field': field(''),
                'a field never filled in': field(),
                'a field with only spaces': field('  \r '),
                'a hidden field': field('Secret', F=4 | HIDDEN),
                'a field that is only printed': field('Secret', F=4 | NOT_ON_SCREEN),
                'a field with no size': field('Secret', Rect=(100, 600, 100, 640)),
                'a field with no height': field('Secret', Rect=(100, 600, 300, 600)),
                'a field with no place': field('Secret', Rect=None),
                'a password': field('Secret', Ff=PASSWORD),
                'a button': field('Secret', FT='/Btn', MK={'CA': 'Secret'}),
                'a ticked box': field('/Secret', FT='/Btn'),
                'a signature': field({'Name': 'Secret'}, FT='/Sig'),
                'a comment': {'Subtype': '/Text', 'Rect': BOX, 'Contents': 'Secret'},
                'a link': {'Subtype': '/Link', 'Rect': BOX, 'Contents': 'Secret'},
                'an empty piece of text': {'Subtype': '/FreeText', 'Rect': BOX},
                'nothing at all': None,
                'something else': 7,
        }.items():
            with self.subTest(what):
                self.assertReads(form(note, field('SQL')), 'SQL')

    def test_a_password_set_on_the_field_above_is_left_out(self):
        self.assertReads(form(field('Secret', Parent='#0'), share=[{'Ff': PASSWORD}]))

    def test_a_field_that_is_on_no_page_is_left_out(self):
        self.assertReads(form(root={'AcroForm': {'Fields': [field('Secret')]}}))

    def test_an_answer_shown_in_several_places_is_read_once(self):
        name = {'FT': '/Tx', 'V': 'Jane Sample'}
        shown = {'Subtype': '/Widget', 'Rect': BOX, 'Parent': '#0'}
        pages = [(show(PAGE), [{**shown, 'F': HIDDEN}, shown, shown]), (show('Page two'), [shown])]
        self.assertReads(pdf(*pages, share=[name]), 'Jane Sample', 'Page two')

    def test_the_same_words_in_two_fields_are_both_read(self):
        self.assertReads(form(field('SQL'), field('SQL')), 'SQL', 'SQL')

    def test_an_answer_the_page_draws_too_is_read_once(self):
        inside = show('Kubernetes lead', 102, 612)
        part = b'q 1 0 0 1 100 600 cm /Part Do Q'
        for what, drawn in {'as text': inside, 'moved into place': b'q 1 0 0 1 90 600 cm ' + show('Kubernetes lead', 12, 12) + b'Q',
                            'just outside': show('Kubernetes lead', 98, 612)}.items():
            with self.subTest(what):
                for box in (BOX, (300, 640, 100, 600)):
                    self.assertReads(form(field('Kubernetes  lead', Rect=box), drawn=show(PAGE) + drawn), 'Kubernetes lead')
        with self.subTest('as a separate part of the page'):
            writer = PdfWriter(clone_from=io.BytesIO(form(field('Kubernetes lead'), drawn=show(PAGE) + part)))
            resources = writer.pages[0]['/Resources']
            resources[NameObject('/XObject')] = thing({'Part': writer._add_object(stream(
                show('Kubernetes lead', 2, 2), Type='/XObject', Subtype='/Form', BBox=[0, 0, 200, 40],
                Resources={'Font': resources['/Font']}))})
            out = io.BytesIO()
            writer.write(out)
            self.assertReads(out.getvalue(), 'Kubernetes lead')

    def test_an_answer_is_not_dropped_because_the_page_has_the_same_word(self):
        # "Go" counts as a skill in the answer, but not in this sentence.
        self.assertReads(form(field('Go'), drawn=show(PAGE) + show('Go above and beyond', 50, 700)),
                         'Go above and beyond', 'Go')
        # Nor because the box has something else printed in it, such as a hint.
        self.assertReads(form(field('R'), drawn=show(PAGE) + show('Results', 102, 612)), 'Results', 'R')
        self.assertReads(form(field('Go'), drawn=show(PAGE) + show('Go above', 50, 700) + show('Skill 1', 102, 612)),
                         'Go above', 'Skill 1', 'Go')
        # Nor because the page has it outside the box.
        self.assertReads(form(field('SQL'), drawn=show(PAGE) + show('SQL', 102, 660)), 'SQL', 'SQL')

    def test_a_faulty_field_with_no_answer_does_not_refuse_the_cv(self):
        faulty = [[1, 'Junior'], ['s'], 7, [ByteStringObject(b'\x9f'), 'Lead'], ['s', 'Senior']]
        for what, (note, lines) in {
                'a choice nobody made': (field('', FT='/Ch', Opt=[['', 'Choose one'], *faulty]), []),
                'choices nobody picked': (field('s', FT='/Ch', Opt=faulty), ['Senior']),
                'a signature with a broken box': (field({}, FT='/Sig', Rect=[1, 2]), []),
                'an empty field with a broken box': (field('', Rect=['/A']), []),
                'a setting of the wrong kind': (field('SQL', F='/A', Ff='/B'), ['SQL']),
        }.items():
            with self.subTest(what):
                self.assertReads(form(note), *lines)

    def test_a_form_we_cannot_read_is_refused(self):
        for what, content in {
                'fields that belong to each other': form(
                    {'Subtype': '/Widget', 'Rect': BOX, 'Parent': '#0'}, share=[{'Parent': '#1'}, {'Parent': '#0'}]),
                'an answer in unknown letters': form(field(ByteStringObject(b'\x9f\xad'))),
                'an answer that is not words': form(field(7)),
                'a choice that is not words': form(field([7], FT='/Ch')),
                'an answer kept as a setting': form(field('/Python')),
                'a form only Adobe can draw': form(root={'NeedsRendering': True}),
        }.items():
            with self.subTest(what), redirect_stdout(io.StringIO()):
                self.assertEqual(read(content), (None, PDF_UNREADABLE))
        self.assertReads(form(root={'NeedsRendering': False}))

    def test_a_scan_with_a_few_answers_typed_on_it_is_still_a_scan(self):
        text, error = read(form(field('Jane Sample'), drawn=b'0 0 9 9 re f'))
        self.assertIsNone(text)
        self.assertIn('scanned', error)
        for pages in ([(b'0 0 9 9 re f', [field('SQL')]), (show(PAGE), [])], [(show(PAGE), []), (show(' '), [field('SQL')])]):
            self.assertIsNone(read(pdf(*pages))[1])

    def test_answers_count_towards_the_reading_limits(self):
        with patch.object(resume_parser, 'MAX_PDF_TEXT_CHARS', len(PAGE.replace(' ', '')) + 3):
            self.assertIsNone(read(form(field('S Q L')))[1])
            self.assertEqual(read(form(field('SQL'), field('R')))[1], resume_parser._PDF_TOO_MUCH)
        with patch.object(resume_parser, 'PDF_EXTRACT_SECONDS', -1):
            for note in (field(), {'Subtype': '/Link'}):
                self.assertEqual(read(form(note, drawn=b''))[1], resume_parser._PDF_TOO_COMPLEX)
        packed = stream(b'A' * 60_000_000).flate_encode()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(read_upload(form(field(packed)), 'pdf')['error'], TOO_HEAVY)

    def test_the_log_never_quotes_the_cv(self):
        log = io.StringIO()
        with redirect_stdout(log):
            read_upload(form(field('Secret name'), field(ByteStringObject(b'Secret\x9f'))), 'pdf')
            read_upload(form(field('/Secret')), 'pdf')
        self.assertIn('CannotReadAll', log.getvalue())
        self.assertNotIn('Secret', log.getvalue())


def mixed(text):
    return form(drawn=f'BT /F2 12 Tf 50 750 Td ({text}) Tj ET'.encode())


class MixedDirectionTests(unittest.TestCase):
    """Lower case is English here and upper case is Hebrew."""

    def test_no_words_are_lost_and_none_run_together(self):
        a, b = '\u05d0', '\u05d1'
        for text, expected in {
                'led python A docker': f'led python {a} docker',
                'A docker B': f'{a} docker {b}',
                'ApythonB': f'{a} python {b}',
                'python': 'python',
                'AB': b + a,   # drawn from left to right, so read from the right
        }.items():
            with self.subTest(text):
                self.assertEqual(read(mixed(text))[0], [expected])

    def test_words_drawn_one_at_a_time_do_not_run_together(self):
        drawn = b'BT /F2 12 Tf 50 750 Td (A) Tj ET BT /F2 12 Tf 60 750 Td (python) Tj ET BT /F2 12 Tf 110 750 Td (B) Tj ET'
        self.assertEqual(read(form(drawn=drawn))[0], ['\u05d0 python \u05d1'])

    def test_skills_with_signs_in_them_stay_whole(self):
        # Drawn from the right, a piece at a time, as LibreOffice does in a table.
        def drawn(*pieces):
            return form(drawn=' '.join(f'BT /F2 12 Tf {x} 750 Td ({piece}) Tj ET' for x, piece in pieces).encode())

        a, b = '\u05d0', '\u05d1'
        for expected, pieces in {
                f'{a} .net {b}': [(200, ' A'), (197, '.'), (174, 'net'), (160, 'B ')],
                f'{b}{a} .net': [(100, 'AB'), (120, ' .net ')],   # as Chrome does
                f'{a} c++ {b}': [(200, ' A'), (170, 'c++'), (150, 'B ')],
                f'{a} c# {b}': [(200, ' A'), (170, 'c#'), (150, 'B ')],
                # The signs at the two ends of the Hebrew piece belong to the words beside it.
                f'c++ {a} .net': [(200, 'c'), (160, '. A ++'), (130, 'net')],
                f'c# {a} .net': [(200, 'c'), (160, '. A #'), (130, 'net')],
                f'b.a. {a}, 2015': [(200, 'b.a'), (160, ' ,A .'), (130, '2015')],
        }.items():
            with self.subTest(expected):
                text = read(drawn(*pieces))[0][0]
                self.assertEqual(text.split(), expected.split())
                skills = set().union(*extract_keywords_from_text(text).values())
                self.assertLessEqual({w for w in text.split() if w[-1] in '+#.' or w == '.net'}, skills)

    def test_signs_drawn_on_their_own_stay_where_they_were(self):
        drawn = b'BT /F2 12 Tf 50 750 Td (b.a) Tj ET BT /F2 12 Tf 65 750 Td (.) Tj (A) Tj ET'
        self.assertEqual(read(form(drawn=drawn))[0], ['b.a. \u05d0'])

    def test_no_sign_is_lost(self):
        text = read(mixed('.A net ,B+'))[0][0]
        self.assertEqual(sorted(text.replace(' ', '')), sorted('.\u05d0net,\u05d1+'))

    def test_a_space_goes_where_the_directions_meet(self):
        a = '\u05d0'
        for text, expected in {
                f'{a}.net': f'{a} .net', f'{a}c++{a}': f'{a} c++ {a}', f'c#{a}': f'c# {a}', f'b.a.{a}2015': f'b.a. {a} 2015',
                f'c#, {a}, .net': f'c#, {a}, .net', 'C++ and C#': 'C++ and C#',
        }.items():
            with self.subTest(text):
                self.assertEqual(pdf_text.keep_directions_apart(text), expected)

    def test_every_character_still_counts_once(self):
        with patch.object(resume_parser, 'MAX_PDF_TEXT_CHARS', 8):
            self.assertIsNone(read(mixed('ApythonB'))[1])
            self.assertEqual(read(mixed('ApythonsB'))[1], resume_parser._PDF_TOO_MUCH)


class ScoreTests(unittest.TestCase):
    JOB = 'Required: Python, Kubernetes and Terraform. You will run our cloud services with a small team.'

    def scan(self, content):
        product.limiter.enabled = False
        self.addCleanup(setattr, product.limiter, 'enabled', True)
        with redirect_stdout(io.StringIO()):
            reply = product.app.test_client().post('/api/scan', data={
                'job_description': self.JOB, 'resume_file': (io.BytesIO(content), 'cv.pdf')})
        return reply.status_code, reply.get_json()

    def test_typed_skills_count_as_much_as_on_the_page(self):
        plain = self.scan(form(drawn=show(PAGE) + show('Kubernetes, Terraform', 50, 700)))[1]
        self.assertIn('kubernetes', str(plain['matched_keywords']).lower())
        for what, content in {
                'typed': form(field('Kubernetes, Terraform')),
                'typed, and drawn by the page': form(
                    field('Kubernetes, Terraform'), drawn=show(PAGE) + show('Kubernetes, Terraform', 102, 612)),
        }.items():
            with self.subTest(what):
                typed = self.scan(content)[1]
                for name in ('match_score', 'matched_keywords', 'missing_keywords', 'ats_formatting'):
                    self.assertEqual(typed[name], plain[name], name)

    def test_skills_next_to_hebrew_count(self):
        reply = self.scan(mixed('ABpythonC kubernetes, terraformAB'))[1]
        self.assertEqual(reply['missing_keywords'], self.scan(mixed('python kubernetes, terraform'))[1]['missing_keywords'])
        self.assertIn('kubernetes', str(reply['matched_keywords']).lower())

    def test_the_clinic_sends_no_passport_number_typed_into_a_form(self):
        # The labels are on the page, so they are read before the answers.
        for number in ('12345678', 'A1234 5678', 'a 12345678', 'AB 12 34 56 C', '12-34-56-78', '12345678, expires 2030'):
            with self.subTest(number):
                labels = show('Full name:', 50, 700) + show('Passport or ID number:', 50, 650)
                text = '\n'.join(read(form(
                    field('Jane Sample'), field(number), field('2019 - 2023'), drawn=show(PAGE) + labels))[0])
                self.assertIn(number, text)
                sent = product.clinic.remove_identifiers(text)
                self.assertNotIn(number.split(',')[0], sent)
                self.assertIn('Jane Sample\n[removed]', sent)
                self.assertIn('2019 - 2023', sent)

    def test_a_form_we_cannot_read_gets_no_score(self):
        self.assertEqual(self.scan(form(field(7))), (400, {'error': PDF_UNREADABLE}))


class SameAsBeforeTests(unittest.TestCase):
    """So their scores can't change: everything after this step only sees the text."""

    WORDS = ['Python', 'led', 'a team', 'SQL', 'café', 'C++', '2019-2024', '£30k', '  ', 'naïve', '(R)']

    def make(self, pick):
        made = FPDF()
        made.set_auto_page_break(pick.random() < 0.5)
        for _ in range(pick.randint(1, 3)):
            made.add_page()
            for _ in range(pick.randint(0, 12)):
                made.set_font(pick.choice(['Helvetica', 'Times', 'Courier']), pick.choice(['', 'B']), pick.randint(6, 20))
                text = ' '.join(pick.choices(self.WORDS, k=pick.randint(1, 8)))
                kind = pick.random()
                if kind < 0.4:
                    made.multi_cell(pick.choice([0, 60]), 6, text, align=pick.choice('LJRC'), new_x='LMARGIN')
                elif kind < 0.6:
                    made.cell(40, 6, text, link='https://example.com', new_x='LMARGIN')
                elif kind < 0.8:
                    with made.rotation(pick.choice([90, 180, 45]), 80, 80):
                        made.text(pick.randint(5, 150), pick.randint(5, 250), text)
                else:
                    made.text(pick.randint(5, 150), pick.randint(5, 250), text)
        writer = PdfWriter(clone_from=io.BytesIO(bytes(made.output())))
        for page in writer.pages:
            page[NameObject('/Annots')] = ArrayObject([*page.get('/Annots', []), *map(thing, (
                field(), field(''), field('/Yes', FT='/Btn'), {'Subtype': '/Text', 'Contents': 'A note'}))])
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()

    def test_the_same_text_for_files_that_were_read_in_full(self):
        files = [self.make(random.Random(seed)) for seed in range(100)]
        # A process of its own, because ours has changed how pypdf reads a line.
        code = ('import io, json, sys; from pypdf import PdfReader\n'
                'files = map(bytes.fromhex, json.load(sys.stdin))\n'
                'print(json.dumps(["\\n".join(filter(None, (page.extract_text() for page in PdfReader(io.BytesIO(one)).pages)))'
                ' for one in files]))')
        done = subprocess.run([sys.executable, '-c', code], input=json.dumps([one.hex() for one in files]),
                              capture_output=True, text=True, check=True, cwd=REPO)
        before = [clean_text(text) or None for text in json.loads(done.stdout)]
        for seed, (content, expected) in enumerate(zip(files, before)):
            text = resume_parser.extract_text_from_pdf(io.BytesIO(content))[0]
            self.assertEqual(text, expected, f'seed {seed}')
        self.assertGreater(sum(map(bool, before)), 80)


if __name__ == '__main__':
    unittest.main()
