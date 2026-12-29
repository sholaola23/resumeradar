"""How long a CV is, for text with and without spaces between words."""
import re

# Written Chinese and Japanese has no spaces. About two characters say what
# one English word does (1,000 words come to 1,600 to 2,500 characters).
_UNSPACED = "\u3005\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uff66-\uff9f\U00020000-\U0003ffff"
_UNSPACED_LETTER = re.compile(f"[{_UNSPACED}]")
_UNSPACED_TEXT = re.compile(f"[{_UNSPACED}\u3000-\u303f\uff01-\uff0f\uff1a-\uff20\uff3b-\uff40\uff5b-\uff65]+")


def count_words(text):
    """How many words long `text` is. Chinese and Japanese are estimated."""
    letters = len(_UNSPACED_LETTER.findall(text))
    if not letters:
        return len(text.split())
    return len(_UNSPACED_TEXT.sub(" ", text).split()) + (letters + 1) // 2
