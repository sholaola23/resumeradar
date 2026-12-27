"""The one place that turns a Claude reply into data the site can show.

A reply can be cut off, hold the wrong types, miss fields, add fields, or not
be JSON at all. Everything that reads a reply goes through read_json() or
read_text(), so callers only ever get plain text in the shape they asked for,
plus which parts are missing so they can say so. No raw JSON gets through.

tests/test_ai_reply.py finds every function that calls Claude and feeds it
broken replies, so a new one has to be added there.
"""

import json
import re

# What a text field must be. REQUIRED: an entry without it is left out.
# OPTIONAL: may be empty.
REQUIRED = "required"
OPTIONAL = "optional"
OTHER = "other sections"

# strict=False accepts a real line break inside a string.
_decoder = json.JSONDecoder(strict=False)
_CLOSER = {"{": "}", "[": "]"}
# JSON or a code block, anywhere in the text. Braces, brackets and quoted words
# that people do write ("{Hiring Manager}", 'the heading "summary": rename it')
# are not matched.
_CODE = re.compile(r"""
    ```
    | \{\s*(["'] | \w+\s*:)            # {"name  {name:
    | \[\s*["'{]                       # ["  [{
    | "[a-z]+_[a-z_]+"\s*:             # "field_name":
    | "[a-z]+"\s*:\s*([\[{] | "[^"\n]*"\s*([,}\]]|$))   # "name": [   "name": "whole value",
    | "\s*:\s*"[^"\n]*"\s*[}\]]          # : "value"}
""", re.VERBOSE | re.MULTILINE)
# What follows a finished string when only a comma is missing: a space, then
# another whole string.
_NEXT_STRING = re.compile(r'\s+"(?:[^"\\]|\\.)*"\s*[,:\]}]')
# One or more fence marks in a row, each with its label, such as ```plain-text.
# Only a fence that starts a line can have a space before the label.
_FENCE = re.compile(r"(?:(?:^[ \t]*`{3,}(?:[ \t]*[\w.+#-]*[ \t]*(?:\n|\Z))?"
                    r"|`{3,}(?:[\w.+#-]*[ \t]*(?:\n|\Z))?)\s*)+", re.MULTILINE)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _reply_text(message):
    """Text of the first text block. content[0] is not guaranteed to be text
    on models that can emit thinking blocks. A refusal is not an answer."""
    if getattr(message, "stop_reason", None) == "refusal":
        return ""
    for block in getattr(message, "content", None) or []:
        text = getattr(block, "text", None)
        if getattr(block, "type", None) == "text" and isinstance(text, str) and text:
            return text
    return ""


def _looks_like_code(text):
    """True for JSON, a code block or bare symbols where a sentence should be."""
    return bool(_CODE.search(text)) or (bool(text.strip()) and not any(c.isalnum() for c in text))


def _is_introduction(text):
    """True for one short sentence such as "Here is your letter:"."""
    return text.endswith(":") and not re.search(r"\n|\.\s", text) and len(text) <= 100


def blank(spec):
    """The empty value for a spec."""
    if isinstance(spec, list):
        return []
    return {key: blank(part) for key, part in spec.items()} if isinstance(spec, dict) else ""


def _parse(text):
    """(object, unfinished field) from the first JSON object in text.

    When the JSON breaks off or goes wrong part-way, everything finished
    before that point is kept and the open brackets are closed in the order
    they were opened. `unfinished` is the top-level field it broke off in.
    """
    start = re.search(r'\{\s*["}]', text)
    if not start:
        return None, None
    text = text[start.start():].rstrip()
    try:
        return _decoder.raw_decode(text)[0], None
    except RecursionError:
        return None, None
    except json.JSONDecodeError as error:
        broken_at = error.pos

    # Places the text could end after a finished value, with what closes it.
    cuts, still_open, in_string, escaped = [], [], False, False
    # A string that ends just before the break is finished if the text stops
    # there or only a comma is missing. Otherwise the break is a quote mark
    # inside a longer string, and half a sentence must not pass as a whole one.
    last = len(text[:broken_at].rstrip())
    if last < len(text) and not _NEXT_STRING.match(text, last):
        last = -1
    for i, char in enumerate(text[:broken_at]):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
                if i + 1 == last:
                    cuts.append((i + 1, "".join(reversed(still_open))))
        elif char == '"':
            in_string = True
        elif char in "{[":
            still_open.append(_CLOSER[char])
            cuts.append((i + 1, "".join(reversed(still_open))))
        elif char in "}]":
            still_open.pop()
            cuts.append((i + 1, "".join(reversed(still_open))))
        elif char == ",":
            cuts.append((i, "".join(reversed(still_open))))
    for end, closers in reversed(cuts):
        try:
            data = _decoder.decode(text[:end] + closers)
        except json.JSONDecodeError:
            continue  # ended on a field name with no value
        except RecursionError:
            break
        return data, next(reversed(data), None) if len(closers) > 1 else None
    return None, None


def _texts(value):
    """Every text and number inside value, as plain words with a space each side."""
    waiting, found = [value], []
    while waiting:
        item = waiting.pop()
        if isinstance(item, (dict, list)):
            waiting.extend(item.values() if isinstance(item, dict) else item)
        elif item is not None and not isinstance(item, bool):
            found.append(" " + " ".join(re.findall(r"\w+", str(item).lower())) + " ")
    return [text for text in found if text.strip()]


def _loses_text(value, spec, may_drop):
    """True when a field we did not ask for, and may not drop, holds text that
    the fields we keep don't."""
    kept = " ".join(_texts([value.get(key) for key in spec]))
    return any(text not in kept for key, extra in value.items()
               if key not in spec and key.lower() not in may_drop for text in _texts(extra))


def _clean(value, spec, may_drop=None):
    """(value in the shape of spec, or None if it can't be; nothing was lost)."""
    if isinstance(spec, list):
        if not isinstance(value, list):
            return None, False
        cleaned = [_clean(item, spec[0], may_drop) for item in value]
        return [item for item, _ in cleaned if item is not None], all(ok for _, ok in cleaned)
    if isinstance(spec, dict):
        if not isinstance(value, dict):
            return None, False
        out, whole = {}, may_drop is None or not _loses_text(value, spec, may_drop)
        for key, part in spec.items():
            cleaned, ok = _clean(value.get(key), part, may_drop)
            whole = whole and ok
            if cleaned is None:
                if part == REQUIRED:
                    return None, False
                cleaned = blank(part)
            out[key] = cleaned
        return out, whole
    if value is None and spec == OPTIONAL:
        return "", True
    if not isinstance(value, str):
        return None, False
    # Half of an emoji pair can't be sent or signed, so it is dropped.
    text = _CONTROL.sub("", value).encode("utf-8", "ignore").decode("utf-8").strip()
    if _looks_like_code(text) or (not text and spec == REQUIRED):
        return None, False
    return text, True


def read_json(message, schema, may_drop=None):
    """Read a JSON reply.

    schema maps each field to REQUIRED, OPTIONAL, [spec] or {name: spec}.
    Returns (data, missing): data holds every schema field and nothing else,
    None where the reply had nothing usable. missing lists, in schema order,
    the fields that were absent, wrong or cut short, even if part was kept.
    With may_drop (field names), text in any other field we did not ask for
    also counts as lost. Beside the schema's own fields it is reported as OTHER.
    """
    parsed, unfinished = _parse(_reply_text(message))
    parsed = parsed or {}
    data, missing = {}, []
    for field, spec in schema.items():
        data[field], whole = _clean(parsed.get(field), spec, may_drop) if field in parsed else (None, False)
        if not whole or field == unfinished:
            missing.append(field)
    if may_drop is not None and _loses_text(parsed, schema, may_drop):
        missing.append(OTHER)
    return data, missing


def read_text(message):
    """Read a plain-text reply: (text, whole).

    A reply that hit the length limit is trimmed to its last full sentence
    and whole is False. Empty text means there was nothing usable.
    """
    text = _CONTROL.sub("", _reply_text(message)).encode("utf-8", "ignore").decode("utf-8")
    # A fence wraps the answer when it is closed and holds nearly all of the
    # reply, or holds all of it after an introduction. Any other fence is stray:
    # only its marks go, because the text on both sides may be part of the answer.
    before, *rest = [piece.strip() for piece in _FENCE.split(text)]
    text = "\n\n".join(filter(None, [before, *rest]))
    if rest and (len(rest) > 1 and len(rest[0]) >= 0.75 * len(text)
                 or (not before or _is_introduction(before)) and not any(rest[1:])):
        text = rest[0]
    if _looks_like_code(text) or _is_introduction(text):
        return "", False
    if getattr(message, "stop_reason", None) != "max_tokens":
        return text, bool(text)
    ends = [m.end() for m in re.finditer(r"[.!?][\"'”’)]*(?=\s|\Z)", text)]
    return (text[:ends[-1]] if ends else ""), False
