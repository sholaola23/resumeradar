"""The stylesheets, stand-alone pages and site emails only use the values in docs/DESIGN.md."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SPACING = {0, 4, 8, 12, 16, 24, 32, 48, 64}
FONT_SIZES = {14, 16, 18, 24, 32, 36, 40, 52}
RADII = {'0', '4px', '8px', '16px', '999px', '50%'}
WEIGHTS = {'400', '600'}
LINE_HEIGHTS = {'1', '1.1', '1.3', '1.5'}
BREAKPOINTS = {'(min-width: 600px)', '(min-width: 840px)', '(max-width: 599px)'}

SPACE_PROPS = re.compile(r'^(margin|padding|gap|row-gap|column-gap|scroll-margin-top)(-\w+)*$')
# Lines up the tick inside its 24px circle: a box height, not a text setting.
LINE_HEIGHT_EXCEPTIONS = {'20px'}
SR_ONLY_MARGIN = {'-1px'}
COLOUR = re.compile(r'#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(')


def _read(*path):
    with open(os.path.join(ROOT, *path), encoding='utf-8') as handle:
        return handle.read()


def _px(value):
    match = re.fullmatch(r'(-?[\d.]+)(px|rem)?', value)
    if not match:
        return None
    return float(match[1]) * (16 if match[2] == 'rem' else 1)


def problems(declarations):
    """Every (property, value) that is not in the spec."""
    found = []
    for prop, value in declarations:
        # Tokens are checked where they are defined, so only literals matter here.
        literal = re.sub(r'var\([^()]*\)', '', value)
        words = [w for w in re.split(r'[\s/(),]+', literal) if w]
        bad = False
        if SPACE_PROPS.match(prop) or prop.startswith('--space'):
            bad = any(_px(w) is not None and _px(w) not in SPACING and w not in SR_ONLY_MARGIN
                      for w in words if w != '2')  # "2 *" in calc()
        elif prop == 'font-size' or prop.startswith('--text'):
            bad = any(_px(w) is not None and _px(w) not in FONT_SIZES for w in words)
            bad = bad or (prop == 'font-size' and any(w.endswith(('em', '%')) and _px(w) is None for w in words))
        elif 'radius' in prop:
            bad = any(w not in RADII for w in words)
        elif prop == 'font-weight':
            bad = any(w not in WEIGHTS | {'inherit'} for w in words)
        elif prop == 'line-height' or prop.startswith('--leading'):
            bad = any(w not in LINE_HEIGHTS | LINE_HEIGHT_EXCEPTIONS for w in words)
        elif prop == 'text-transform':
            bad = True
        if bad:
            found.append(f'{prop}: {value}')
    return found


def css_declarations(css):
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    for body in re.findall(r'\{([^{}]*)\}', css):
        yield from inline_declarations(body)


def inline_declarations(style):
    for part in re.split(r';(?![^()]*\))', style):
        prop, colon, value = part.partition(':')
        if colon:
            yield prop.strip(), value.strip()


class DesignTokenTests(unittest.TestCase):
    def sheets(self):
        return {name: _read('static', 'css', name) for name in ('style.css', 'clinic.css')}

    def test_stylesheets_use_only_values_from_the_spec(self):
        for name, css in self.sheets().items():
            with self.subTest(name):
                self.assertEqual(problems(css_declarations(css)), [])

    def test_colours_are_only_set_in_root(self):
        for name, css in self.sheets().items():
            with self.subTest(name):
                css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
                css = re.sub(r':root\s*\{[^{}]*\}', '', css)
                raw = [d for d in css_declarations(css) if COLOUR.search(d[1])]
                self.assertEqual(raw, [])

    def test_breakpoints(self):
        for name, css in self.sheets().items():
            with self.subTest(name):
                used = set(re.findall(r'\((?:min|max)-width:[^)]*\)', css))
                self.assertLessEqual(used, BREAKPOINTS)

    def test_every_token_used_is_defined(self):
        app_js = _read('static', 'js', 'app.js')
        for name, css in self.sheets().items():
            with self.subTest(name):
                defined = set(re.findall(r'(--[\w-]+)\s*:', css))
                used = set(re.findall(r'var\((--[\w-]+)\)', css))
                if name == 'style.css':
                    used |= set(re.findall(r'var\((--[\w-]+)\)', app_js))
                self.assertEqual(used - defined, set())

    def test_stand_alone_pages(self):
        tokens = _read('static', 'css', 'style.css').upper()
        for page in ('404.html', 'confirm_email.html'):
            with self.subTest(page):
                css = re.search(r'<style>(.*?)</style>', _read('templates', page), re.S)[1]
                self.assertEqual(problems(css_declarations(css)), [])
                unknown = [c for c in re.findall(r'#[0-9a-fA-F]{6}', css) if c.upper() not in tokens]
                self.assertEqual(unknown, [])

    def test_site_emails(self):
        app = _read('app.py')
        tokens = _read('static', 'css', 'style.css').upper()
        for name in ('_send_confirm_email', 'email_report'):
            with self.subTest(name):
                body = app[app.index(f'def {name}('):]
                html = re.search(r'html_body = f"""(.*?)"""', body, re.S)[1]
                styles = re.findall(r'style="([^"]*)"', html)
                self.assertGreater(len(styles), 5)
                declarations = [d for s in styles for d in inline_declarations(s)]
                self.assertEqual(problems(declarations), [])
                unknown = [c for c in re.findall(r'#[0-9a-fA-F]{6}', html) if c.upper() not in tokens]
                self.assertEqual(unknown, [])

    def test_scripts_set_no_raw_colours_and_no_emoji(self):
        for script in ('app.js', 'share.js', 'feedback.js', 'clinic.js'):
            with self.subTest(script):
                source = _read('static', 'js', script)
                self.assertEqual(re.findall(r"#[0-9a-fA-F]{6}\b", source), [])
                self.assertEqual(re.findall('[\u26a0\u2705\u274c\u2139\U0001f300-\U0001faff]', source), [])

    def test_the_check_catches_bad_values(self):
        bad = 'a{padding:10px} b{font-size:15px} c{border-radius:12px} d{font-weight:700} ' \
              'e{margin:0 auto 1.1rem} f{line-height:1.7} g{text-transform:uppercase}'
        self.assertEqual(len(problems(css_declarations(bad))), 7)


if __name__ == '__main__':
    unittest.main()
