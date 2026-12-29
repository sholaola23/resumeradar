"""
ResumeRadar -- PDF Report Generator
Generates a branded, formatted PDF report from scan data using fpdf2.
"""

from fpdf import FPDF
from datetime import datetime

from backend.score_format import whole_percent

from backend.site_copy import STRAPLINE, PRIVACY_LINE
from backend.keyword_engine import display_keyword

# Paper and ink, the same colours as the site (docs/DESIGN.md).
INK = (16, 22, 29)
TEXT = (70, 80, 90)
MUTED = (85, 96, 107)
GREEN = (14, 92, 74)
AMBER = (180, 83, 9)
RED = (185, 28, 28)
LINE = (221, 226, 224)
PANEL = (236, 239, 238)

# Text sizes in points. Gaps (ln) are 2, 4 or 8 mm.
SMALL, BODY, HEADING, BRAND, SCORE = 9, 11, 16, 20, 40

# Category percentages are only shown when the job names at least this many terms.
MIN_TERMS_FOR_CATEGORY_SCORE = 3


def category_count(key, matched, total):
    """The same words as categoryCount in static/js/scan-utils.js."""
    if key != 'action_verbs':
        return f'{matched} of {total} found'
    return f'{matched} found, aim for {total}' if matched < total else f'{matched} found'


def _safe(text):
    """Replace Unicode characters that core PDF fonts can't handle."""
    if not text:
        return text
    replacements = {
        '\u2014': '--',   # em dash
        '\u2013': '-',    # en dash
        '\u2018': "'",    # left single quote
        '\u2019': "'",    # right single quote
        '\u201c': '"',    # left double quote
        '\u201d': '"',    # right double quote
        '\u2026': '...',  # ellipsis
        '\u2022': '*',    # bullet
        '\u2192': '->',   # right arrow
        '\u2190': '<-',   # left arrow
        '\u2713': '[x]',  # check mark
        '\u2717': '[ ]',  # cross mark
        '\u00a0': ' ',    # non-breaking space
    }
    for char, replacement in replacements.items():
        text = text.replace(char, replacement)
    # Strip any remaining non-latin-1 characters
    try:
        text.encode('latin-1')
    except UnicodeEncodeError:
        text = text.encode('latin-1', errors='replace').decode('latin-1')
    return text


class ResumeRadarPDF(FPDF):
    """Custom PDF class with ResumeRadar branding."""

    def __init__(self):
        super().__init__()
        self.set_auto_page_break(auto=True, margin=25)

    def header(self):
        """Add branded header to each page."""
        self.set_font('Times', '', BRAND)
        self.set_text_color(*GREEN)
        self.cell(0, 10, 'ResumeRadar', new_x='LMARGIN', new_y='NEXT')
        self.set_font('Helvetica', '', BODY)
        self.set_text_color(*MUTED)
        self.cell(0, 5, STRAPLINE, new_x='LMARGIN', new_y='NEXT')
        self.ln(4)
        # Divider line
        self.set_draw_color(*LINE)
        self.set_line_width(0.3)
        self.line(10, self.get_y(), 200, self.get_y())
        self.ln(4)

    def footer(self):
        """Add footer with branding and page number."""
        self.set_y(-20)
        self.set_draw_color(*LINE)
        self.set_line_width(0.3)
        self.line(10, self.get_y(), 200, self.get_y())
        self.ln(2)
        self.set_font('Helvetica', '', SMALL)
        self.set_text_color(*MUTED)
        self.cell(0, 5, _safe(f'ResumeRadar report, built by Olushola Oladipupo. Page {self.page_no()}/{{nb}}'), align='C')

    def section_title(self, title, emoji=''):
        """Add a styled section title, never left alone at the foot of a page."""
        if self.will_page_break(32):
            self.add_page()
        else:
            self.ln(4)
        self.set_font('Times', '', HEADING)
        self.set_text_color(*INK)
        self.cell(0, 8, _safe(title), new_x='LMARGIN', new_y='NEXT')
        self.set_draw_color(*LINE)
        self.set_line_width(0.3)
        self.line(10, self.get_y(), 200, self.get_y())
        self.ln(4)

    def body_text(self, text, bold=False):
        """Add body text with word wrapping."""
        style = 'B' if bold else ''
        self.set_font('Helvetica', style, BODY)
        self.set_text_color(*TEXT)
        self.multi_cell(0, 5.5, _safe(text), align='L')
        self.ln(2)

    def stat_row(self, label, value, color=None):
        """Add a label-value stat row."""
        self.set_font('Helvetica', '', BODY)
        self.set_text_color(*MUTED)
        self.cell(60, 6, _safe(label))
        if color:
            self.set_text_color(*color)
        else:
            self.set_text_color(*INK)
        self.set_font('Helvetica', 'B', BODY)
        self.cell(0, 6, _safe(str(value)), new_x='LMARGIN', new_y='NEXT')

    def keyword_tag_line(self, category, keywords, tag_type='missing'):
        """Add a line of keywords for a category."""
        if not keywords:
            return
        self.set_font('Helvetica', 'B', BODY)
        self.set_text_color(*TEXT)
        self.cell(0, 6, _safe(category), new_x='LMARGIN', new_y='NEXT')

        self.set_font('Helvetica', '', BODY)
        if tag_type == 'missing':
            self.set_text_color(*RED)
        else:
            self.set_text_color(*GREEN)

        # Join keywords with commas and wrap
        keywords_text = ', '.join(display_keyword(str(k)) for k in keywords)
        self.multi_cell(0, 5, _safe(keywords_text), align='L')
        self.ln(2)


def report_date(now=None):
    """"28 Dec 2026", as on the site (dateText in static/js/scan-utils.js). No time:
    this is the server's clock, which can differ from the reader's."""
    now = now or datetime.now()
    return f'{now.day} {now:%b %Y}'


def generate_pdf_report(scan_data):
    """
    Generate a formatted PDF report from scan results.

    Args:
        scan_data: dict with match_score, category_scores, missing_keywords,
                   matched_keywords, ai_suggestions, ats_formatting, etc.

    Returns:
        bytes: The PDF file content as bytes.
    """
    pdf = ResumeRadarPDF()
    pdf.alias_nb_pages()
    pdf.add_page()

    ai = scan_data.get('ai_suggestions', {}) or {}
    ats = scan_data.get('ats_formatting', {}) or {}

    cat_labels = {
        'technical_skills': 'Technical Skills',
        'soft_skills': 'Soft Skills',
        'certifications': 'Certifications',
        'education': 'Education',
        'action_verbs': 'Action Verbs',
    }

    # -- Report Date --
    pdf.set_font('Helvetica', '', SMALL)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 5, _safe(f'Report generated: {report_date()}'), new_x='LMARGIN', new_y='NEXT')
    pdf.ln(4)

    # ==================================
    # KEYWORD MATCH ESTIMATE
    # ==================================
    score = scan_data.get('match_score', 0)

    # Score color
    if score is None:
        score_color = MUTED
        score_label = 'Not scored'
    elif score >= 75:
        score_color = GREEN
        score_label = 'Strong Match'
    elif score >= 50:
        score_color = AMBER
        score_label = 'Moderate Match'
    else:
        score_color = RED
        score_label = 'Needs Improvement'

    # Big score display
    pdf.set_font('Times', '', BRAND if score is None else SCORE)
    pdf.set_text_color(*score_color)
    pdf.cell(50, 20, 'Not scored' if score is None else f'{whole_percent(score)}%')
    pdf.set_font('Times', '', HEADING)
    pdf.set_text_color(*INK)
    pdf.cell(0, 20, _safe(f'Match estimate -- {score_label}'), new_x='LMARGIN', new_y='NEXT')
    pdf.ln(4)

    pdf.body_text(scan_data.get('score_explanation') or "A keyword match estimate, not an employer ATS score or hiring prediction.")

    # Stats row
    pdf.stat_row('Keywords Matched:', str(scan_data.get('total_matched', 0)), GREEN)
    pdf.stat_row('Keywords Missing:', str(scan_data.get('total_missing', 0)), RED)
    pdf.stat_row('Total Job Keywords:', str(scan_data.get('total_job_keywords', 0)))
    pdf.ln(4)

    # ── AI Summary ──
    if ai.get('summary'):
        pdf.section_title('Summary')
        pdf.body_text(ai['summary'])
    if ai.get('partial_note'):
        pdf.body_text(ai['partial_note'])

    # ══════════════════════════════════════════
    # CATEGORY BREAKDOWN
    # ══════════════════════════════════════════
    pdf.section_title('Category Breakdown', '')

    category_scores = scan_data.get('category_scores', {})
    for key, info in category_scores.items():
        # A bar built on one or two job terms misleads, so it is not shown.
        if info.get('total', 0) < MIN_TERMS_FOR_CATEGORY_SCORE:
            continue

        matched = info.get('matched', 0)
        total = info.get('total', 0)
        # The share found, to match the count beside it; info['score'] is weighted.
        cat_score = matched / total * 100
        label = cat_labels.get(key, key)

        # Color based on score
        if cat_score >= 75:
            bar_color = GREEN
        elif cat_score >= 50:
            bar_color = AMBER
        else:
            bar_color = RED

        # Category name and score text
        pdf.set_font('Helvetica', 'B', BODY)
        pdf.set_text_color(*INK)
        pdf.cell(90, 6, _safe(label))
        pdf.set_text_color(*bar_color)
        pdf.cell(0, 6, _safe(category_count(key, matched, total)), new_x='LMARGIN', new_y='NEXT')

        # Progress bar background
        bar_x = 10
        bar_y = pdf.get_y() + 1
        bar_width = 190
        bar_height = 2

        pdf.set_fill_color(*PANEL)
        pdf.rect(bar_x, bar_y, bar_width, bar_height, 'F')

        # Progress bar fill
        fill_width = (cat_score / 100) * bar_width
        if fill_width > 0:
            pdf.set_fill_color(*bar_color)
            pdf.rect(bar_x, bar_y, fill_width, bar_height, 'F')

        pdf.ln(8)

    # ══════════════════════════════════════════
    # MISSING KEYWORDS
    # ══════════════════════════════════════════
    missing = scan_data.get('missing_keywords', {})
    missing_entries = {k: v for k, v in missing.items() if v and len(v) > 0}

    if missing_entries:
        pdf.section_title('Missing Keywords', '')
        pdf.set_font('Helvetica', '', SMALL)
        pdf.set_text_color(*MUTED)
        pdf.multi_cell(0, 5, 'These keywords appear in the job description but not in your CV. Some may be optional or alternatives to tools you already use.', align='L')
        pdf.ln(4)

        for cat, words in missing_entries.items():
            label = cat_labels.get(cat, cat)
            pdf.keyword_tag_line(label, words, 'missing')

    # ══════════════════════════════════════════
    # MATCHED KEYWORDS
    # ══════════════════════════════════════════
    matched = scan_data.get('matched_keywords', {})
    matched_entries = {k: v for k, v in matched.items() if v and len(v) > 0}

    if matched_entries:
        pdf.section_title('Matched Keywords', '')

        for cat, words in matched_entries.items():
            label = cat_labels.get(cat, cat)
            pdf.keyword_tag_line(label, words, 'matched')

    # ══════════════════════════════════════════
    # AI SUGGESTIONS
    # ══════════════════════════════════════════

    # Strengths
    strengths = ai.get('strengths', [])
    if strengths:
        pdf.section_title('Your Strengths', '')
        for s in strengths:
            pdf.set_font('Helvetica', '', BODY)
            pdf.set_text_color(*GREEN)
            pdf.cell(8, 5.5, '+')
            pdf.set_text_color(*TEXT)
            pdf.multi_cell(0, 5.5, _safe(s), align='L')
            pdf.ln(2)

    # Key Improvements
    improvements = ai.get('critical_improvements', [])
    if improvements:
        pdf.section_title('Key Improvements', '')
        for item in improvements:
            priority = (item.get('priority', 'medium')).upper()
            section = item.get('section', '')
            issue = item.get('issue', '')
            suggestion = item.get('suggestion', '')

            # Priority badge
            if priority == 'HIGH':
                badge_color = RED
            elif priority == 'MEDIUM':
                badge_color = AMBER
            else:
                badge_color = MUTED

            pdf.set_font('Helvetica', 'B', BODY)
            pdf.set_text_color(*badge_color)
            pdf.set_x(10)
            pdf.cell(0, 5.5, _safe(f'[{priority}] {section}'), new_x='LMARGIN', new_y='NEXT')

            pdf.set_font('Helvetica', '', BODY)
            pdf.set_text_color(*TEXT)
            pdf.set_x(10)
            pdf.multi_cell(190, 5.5, _safe(issue), align='L')

            pdf.set_font('Helvetica', 'I', BODY)
            pdf.set_text_color(*GREEN)
            pdf.set_x(10)
            pdf.multi_cell(190, 5.5, _safe(suggestion), align='L')
            pdf.ln(4)

    # Keyword Suggestions
    kw_suggestions = ai.get('keyword_suggestions', [])
    if kw_suggestions:
        pdf.section_title('How to Add Missing Keywords', '')
        for item in kw_suggestions:
            keyword = item.get('keyword', '')
            where = item.get('where_to_add', '')
            how = item.get('how_to_add', '')

            pdf.set_font('Helvetica', 'B', BODY)
            pdf.set_text_color(*INK)
            pdf.cell(0, 5.5, _safe(f'"{keyword}": add to {where}'), new_x='LMARGIN', new_y='NEXT')
            pdf.set_font('Helvetica', '', SMALL)
            pdf.set_text_color(*MUTED)
            pdf.multi_cell(0, 5, _safe(how), align='L')
            pdf.ln(2)

    # Quick Wins
    quick_wins = ai.get('quick_wins', [])
    if quick_wins:
        pdf.section_title('Quick Wins', '')
        for w in quick_wins:
            pdf.set_font('Helvetica', '', BODY)
            pdf.set_text_color(*TEXT)
            pdf.multi_cell(0, 5.5, _safe(f'*  {w}'), align='L')
            pdf.ln(2)

    # ══════════════════════════════════════════
    # ATS FORMATTING CHECK
    # ══════════════════════════════════════════
    ats_issues = ats.get('issues', [])
    ats_tips = ats.get('tips', [])
    contact_info = ats.get('has_contact_info', {})

    if ats_issues or ats_tips or contact_info:
        pdf.section_title('ATS Formatting Check', '')

        # Contact info
        if contact_info:
            pdf.set_font('Helvetica', '', BODY)
            checks = []
            for field in ['email', 'phone', 'linkedin']:
                found = contact_info.get(field, False)
                icon = 'YES' if found else 'NO'
                color = GREEN if found else MUTED
                checks.append((field.title(), icon, color))

            for field_name, status, color in checks:
                pdf.set_text_color(*color)
                pdf.set_font('Helvetica', 'B', BODY)
                pdf.cell(12, 6, status)
                pdf.set_text_color(*TEXT)
                pdf.set_font('Helvetica', '', BODY)
                pdf.cell(40, 6, field_name)

            pdf.ln(8)

        # Issues
        for issue in ats_issues:
            issue_type = issue.get('type', 'info')
            message = issue.get('message', '')
            detail = issue.get('detail', '')

            if issue_type == 'critical':
                icon = '[!!]'
                color = RED
            elif issue_type == 'warning':
                icon = '[!]'
                color = AMBER
            else:
                icon = '[i]'
                color = GREEN

            pdf.set_font('Helvetica', 'B', BODY)
            pdf.set_text_color(*color)
            pdf.cell(12, 5.5, icon)
            pdf.set_text_color(*INK)
            pdf.cell(0, 5.5, _safe(message), new_x='LMARGIN', new_y='NEXT')
            pdf.set_font('Helvetica', '', SMALL)
            pdf.set_text_color(*MUTED)
            pdf.set_x(22)
            pdf.multi_cell(0, 5, _safe(detail), align='L')
            pdf.ln(2)

        # Tips
        if ats_tips:
            pdf.ln(4)
            pdf.set_font('Helvetica', 'B', BODY)
            pdf.set_text_color(*INK)
            pdf.cell(0, 6, 'Pro Tips', new_x='LMARGIN', new_y='NEXT')
            pdf.ln(2)
            for tip in ats_tips:
                pdf.set_font('Helvetica', '', SMALL)
                pdf.set_text_color(*MUTED)
                pdf.multi_cell(0, 5, _safe(f'*  {tip}'), align='L')
                pdf.ln(2)

    # ==================================
    # FOOTER BRANDING
    # ==================================
    pdf.ln(8)
    pdf.set_draw_color(*LINE)
    pdf.set_line_width(0.3)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(4)
    pdf.set_font('Helvetica', 'B', BODY)
    pdf.set_text_color(*GREEN)
    pdf.cell(0, 6, 'ResumeRadar', new_x='LMARGIN', new_y='NEXT')
    pdf.set_font('Helvetica', '', BODY)
    pdf.set_text_color(*TEXT)
    pdf.cell(0, 5, 'ResumeRadar', new_x='LMARGIN', new_y='NEXT')
    pdf.set_text_color(*GREEN)
    pdf.cell(0, 5, 'https://www.linkedin.com/in/olushola-oladipupo/', new_x='LMARGIN', new_y='NEXT')
    pdf.set_text_color(*TEXT)
    pdf.cell(0, 5, 'Check your own CV free at', new_x='LMARGIN', new_y='NEXT')
    pdf.set_text_color(*GREEN)
    pdf.cell(0, 5, 'https://resumeradar.sholastechnotes.com', new_x='LMARGIN', new_y='NEXT',
             link='https://resumeradar.sholastechnotes.com/?utm_source=report_pdf&utm_medium=pdf')
    pdf.ln(2)
    pdf.set_font('Helvetica', '', SMALL)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(0, 5, PRIVACY_LINE, align='L', new_x='LMARGIN', new_y='NEXT')

    # Output as bytes
    return pdf.output()
