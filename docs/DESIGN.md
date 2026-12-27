# ResumeRadar design rules

One set of rules for the site, the clinic page, the emails and the PDF. The look is "Paper and ink" (Shola, 19 Nov 2026): white paper, ink text, one deep green accent, Newsreader headlines, Inter text, pill buttons. These rules sit underneath that look and do not change it.

The values live as tokens at the top of `static/css/style.css`. `tests/test_design_tokens.py` fails if a stylesheet, a stand-alone page or a site email uses a value that is not listed here. To add a value, change this file and the test in the same PR and say why.

## Where the rules come from

Official pages of the six systems, read 23 December 2026. Apple's Human Interface Guidelines (HIG) decide usability and accessibility. The other five were compared for spacing, grid, type and breakpoints.

| System | Spacing | Grid | Type | Breakpoints |
|---|---|---|---|---|
| [Apple HIG](https://developer.apple.com/design/human-interface-guidelines/layout) | No fixed scale; group with space, about 12pt around bordered controls and 24pt around plain ones | Margins and safe areas | Body 17pt, floor 11pt, no light weights, text grows to 200% | By size class |
| [Material 3](https://m3.material.io/foundations/layout/breakpoints/overview) | 4 and 8 | Panes: one below 840, two from 840 | Base 14; 40 to 60 characters a line | 600, 840, 1200, 1600 |
| [Fluent 2](https://fluent2.microsoft.design/layout) | 4px base, with 6, 10, 20, 28, 36 between | 12 columns | 14/20 base; sentence case; left-aligned | 320, 480, 640, 1024, 1366, 1920 |
| [Carbon](https://carbondesignsystem.com/building-blocks/foundations/spacing/overview) | 2, 4, 8, 12, 16, 24, 32, 40, 48, 64, 80 and up | 4, 8 then 16 columns | Productive and expressive sets | 320, 672, 1056, 1312, 1584 |
| [Atlassian](https://atlassian.design/foundations/spacing) | 8px base, 0 to 80 with 6 and 20 | 2, 6 then 12 columns | One heading and body ramp | 320, 480, 768, 1024, 1440, 1768 |
| [Ant Design](https://ant.design/docs/spec/layout) | 8px unit | 24 columns | 14/22 base, 3 to 5 sizes, weights 400 and 500 | 576, 768, 992, 1200, 1600, 1920 |

They clash on the in-between steps (6, 10, 20, 28, 36, 40), the column count and the breakpoints. We took the steps nearly all share, and one source for each of the rest: Apple for control size and accessibility, Material for breakpoints, Fluent and Atlassian for 12 columns, Ant for few sizes and weights.

## Spacing

**0, 4, 8, 12, 16, 24, 32, 48, 64 px.** Nothing in between.

- 4 and 8: inside a control, between a label and its field, between tags.
- 12 and 16: between related items; inside panels and phone cards.
- 24: inside cards, and between cards, from 600px.
- 32 and 48: between groups. 48 and 64: above and below page sections.

Border widths, underline and focus-ring offsets, icon sizes and fixed heights are not spacing.

## Grid and breakpoints

| Width | Columns | Gutter | Page margin |
|---|---|---|---|
| Under 600 | 4 | 16 | 16 |
| 600 to 839 | 8 | 24 | 24 |
| 840 and up | 12 | 24 (48 between hero and form) | 32 |

- **600 and 840 are the only breakpoints.** Write phone styles first.
- The container is 1120px wide, margins included. Everything lines up on its left edge.
- One column on phones. From 600 the form's two panels and small cards sit side by side. From 840 the scan form sits beside the hero, and card grids go to three.
- Reading text stops at 40rem (`--measure`), also inside wide cards. That is about 75 characters a line. It is longer than Material's 40 to 60 on purpose, because the advice comes in short paragraphs and lists, and it stays under the 80 that WCAG suggests.
- Left-align text. Only the 404 page, the confirm page and the file drop box are centred.

## Type

Sizes are in rem, so they follow the reader's own text size. Nothing may scroll sideways with text at 200%, or on a phone with the browser's own page zoom at 200%, which leaves 195px: rows wrap and long words break. The user check tests both on every page it opens.

| Token | Size | Use |
|---|---|---|
| small | 14 | Notes, tags, footer. The smallest size allowed |
| body | 16 | All reading text, fields and buttons |
| large | 18 | Lead paragraphs, h3, the scan button |
| title | 24 | Card and dialog titles |
| heading | 32 | Page section titles; page titles on phones; statistics |
| page | 40 | Page titles from 600px; the score |
| hero | 36 to 52 | Home and role page headline |

- Newsreader 400 for h1, h2, dialog titles and large figures. Inter for everything else.
- Weights 400 and 600 only.
- Line height 1.1 for headlines, 1.3 for titles and buttons, 1.5 for text (1 for single figures and icons).
- Sentence case. No all-capitals labels.

## Colour

- Use tokens only. No raw colour outside `:root`.
- Green (`--primary`) is the accent, the main action and good news. Amber is a warning, red a problem.
- Text meets 4.5:1. The edge of a field meets 3:1 (`--field`).
- Never colour alone: a status also has a mark (✓, ✕, !) and words. No emoji.
- Score bands match in the ring, bars, email and PDF: green from 75, amber from 50, red below.

## Corners

4 for inline marks, 8 for fields and panels, 16 for cards and dialogs, pill for buttons, tabs and tags, 50% for circles.

## Components

- **Controls** are at least 44px high; the main scan button is 52. Keyword tags may be 32, above Apple's 28 minimum, because a row of 44px tags pushes the list apart.
- **Buttons** come in three kinds. Primary (green fill) is the next step. Secondary (ink outline) is every other action, sharing included. Quiet (underlined text) is a small action beside text.
- **Cards**: white, 1px border, radius 16, padding 16 on phones and 24 above.
- **Panels** inside a card: pale fill, no border, radius 8, padding 16 (8 by 16 for one-line rows).
- **Focus**: 3px green ring, 3px away, on everything. White on the dark card.
- **Motion** runs only when the reader has not asked for less of it.

## Pages with extra rules

- **Clinic** (`clinic.css`): same values, but system fonts and one small file for slow phones. A printed guide shows its labels and order, so don't change either.
- **404 and confirm-email**: styles are inline so they render if the stylesheet fails.
- **Emails**: inline styles in px, Georgia for headlines, a table where columns are needed.
- **PDF**: Times and Helvetica (built in), sizes 9, 11, 16, 20 and 40pt, gaps of 2, 4 or 8mm.
- **CV builder**: switched off, so it is not restyled. Restyle it before it is ever switched on.

## Choices already made

Shola has accepted these, so don't ask again or change them without a new decision.

- The scan form sits beside the headline from 840px.
- Scores from 30 to 49 are red in the coverage meter, as in the ring.
- WhatsApp and LinkedIn share buttons use the ink outline, not brand colours.
- The report email and PDF use the site's green.
- The clinic mentions blocked cookies after "Check my CV" is pressed, not straight after the code.
- If the script fails on a role page, the visitor lands on the home page with the message.
- When the browser blocks site data, the scan works and the history card is left out, with no extra line.
- The scan button is never disabled while the script loads. If the script can't run, a message under the button says so.
