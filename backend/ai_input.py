"""The one place that shortens a visitor's text before it goes to Claude.

Prompts have length limits, so that each call has a known cost. When a limit
leaves something out, the result has to say so: PromptText shortens each piece
of text and collects the sentences to show. It also has to say so to Claude, or
the advice calls things missing that it was never sent: put cut_short() in the
prompt, after the text.

tests/test_ai_input.py fails if text is shortened for a prompt anywhere else,
and checks that every function that calls Claude says what it left out.
"""

import json
import re


def shorten(text, max_chars):
    """The start of text, ending on a sentence where there is one."""
    if len(text) <= max_chars:
        return text
    start = text[:max_chars]
    for end in ('.', '\n', ';', ')'):
        pos = start.rfind(end)
        while end == '.' and pos > 0 and text[pos + 1:pos + 2].strip():  # inside "Node.js"
            pos = start.rfind(end, 0, pos)
        if pos > max_chars * 0.7:  # don't cut too aggressively
            return start[:pos + 1]
    return start


def first(words, limit):
    """The start of one of our own keyword lists. Nothing is lost to the
    visitor, because the report shows these lists in full."""
    return words[:limit]


class PromptText:
    """The text for one prompt, and what was left out of it.

    quote: name the last words read. Only for an answer that is never saved or
    emailed, because CV text may not go to either (tests/test_ai_input.py).
    """

    def __init__(self, quote=False):
        self.left_out = {}  # what was cut: the sentence that says so
        self._quote = quote
        self.cv_read, self.cv_unread = "", ""

    def _start_of(self, name, text, max_chars):
        sent = shorten(text, max_chars)
        if text[len(sent):].strip():
            if self._quote:
                last_words = " ".join(sent.split()[-8:])[-80:].strip(" .,;:")
                read = f"read nothing after \u201c{last_words}\u201d"
            else:
                read = f"only read about the first {max(1, 100 * len(sent) // len(text.rstrip()))}% of it"
            self.left_out[name] = f"{name} is long, so the AI {read}."
        return sent

    def cv(self, text, max_chars):
        self.cv_read = self._start_of("Your CV", text, max_chars)
        # A word that was cut in two was not read.
        half_word = re.search(r"\S*$", self.cv_read)[0] if text[len(self.cv_read):][:1].strip() else ""
        self.cv_unread = text[len(self.cv_read) - len(half_word):] if len(self.cv_read) < len(text) else ""
        return self.cv_read

    def job(self, text, max_chars):
        return self._start_of("The job description", text, max_chars)

    def cut_short(self):
        """What to tell Claude about text it was not sent: a line for each
        piece, or "" when it was sent everything."""
        lines = []
        if "Your CV" in self.left_out:
            lines.append("CV CUT SHORT: The CV carries on after the text above and you have not been sent the rest. "
                         "Never say or suggest that a skill, tool, qualification, job or section is missing, not "
                         "mentioned or not known because you did not see it.")
        if "The job description" in self.left_out:
            lines.append("JOB DESCRIPTION CUT SHORT: The job description carries on after the text above. "
                         "Never say that it does not ask for or mention something.")
        return "".join(f"\n{line}" for line in lines)

    def cv_without_middle(self, text, sent):
        """sent: the text already shortened by leaving out its middle."""
        if sent != text:
            self.left_out["Your CV"] = "Your CV is long, so the AI did not read all of it."
        return sent

    def section(self, name, items, limit, max_chars=None):
        """The start of one list from the CV builder form, as JSON, or as
        plain words when there is no max_chars."""
        kept = items[:limit]
        whole = ', '.join(kept) if max_chars is None else json.dumps(kept, indent=2)
        sent = whole[:max_chars]
        if len(kept) < len(items) or sent != whole:
            self.left_out[name] = f"Your {name} section is long, so the AI did not read all of it."
        return sent

    def note(self, advice=""):
        """What to tell the visitor, or "" when Claude was sent everything."""
        return " ".join(filter(None, [*self.left_out.values(), advice])) if self.left_out else ""
