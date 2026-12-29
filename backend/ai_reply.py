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
    they were opened. `unfinished` is the top-level field it broke off in, or
    "" when something was lost after the last field kept.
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
        if len(closers) > 1:
            return data, next(reversed(data), None)
        return data, "" if re.match(r'[\s,]*"\w', text[end:]) else None
    return None, None


def _has_extras(value, spec):
    """True when a field we did not ask for holds anything but blanks."""
    waiting = [extra for key, extra in value.items() if key not in spec]
    while waiting:
        item = waiting.pop()
        if isinstance(item, (dict, list)):
            waiting.extend(item.values() if isinstance(item, dict) else item)
        elif item not in (None, False) and str(item).strip():
            return True
    return False


def _clean(value, spec, exact=False, also=None, path="", problems=None):
    """(value in the shape of spec, or None if it can't be; nothing was lost).

    also and problems are as in read_json. path is the field's place in the
    schema, so it is made of our names only."""
    also = also or {}
    problems = [] if problems is None else problems
    if isinstance(spec, list):
        if not isinstance(value, list):
            problems.append(f"{path} is not a list")
            return None, False
        cleaned = [_clean(item, spec[0], exact, also, path, problems) for item in value]
        return [item for item, _ in cleaned if item is not None], all(ok for _, ok in cleaned)
    if isinstance(spec, dict):
        if not isinstance(value, dict):
            problems.append(f"{path} entry is not an object")
            return None, False
        out, whole = {}, not (exact and _has_extras(value, spec))
        for key, part in spec.items():
            name = key
            if key not in value and also.get(key) in value:
                name = also[key]
                problems.append(f"{path}.{key} sent as {name}")
            cleaned, ok = _clean(value.get(name), part, exact, also, f"{path}.{key}", problems)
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
        problems.append(f"{path} is {'absent' if value is None else 'not text'}")
        return None, False
    # Half of an emoji pair can't be sent or signed, so it is dropped.
    text = _CONTROL.sub("", value).encode("utf-8", "ignore").decode("utf-8").strip()
    if _looks_like_code(text) or (not text and spec == REQUIRED):
        problems.append(f"{path} {'looks like code' if text else 'is empty'}")
        return None, False
    return text, True


def read_json(message, schema, exact=False, also=None, problems=None):
    """Read a JSON reply.

    schema maps each field to REQUIRED, OPTIONAL, [spec] or {name: spec}.
    Returns (data, missing): data holds every schema field and nothing else,
    None where the reply had nothing usable. missing lists, in schema order,
    the fields that were absent, wrong or cut short, even if part was kept.
    With exact, a filled-in field we did not ask for also counts as lost, and
    one beside the schema's own fields is reported as OTHER.
    also maps a field inside an entry to a second name to look under when
    the entry doesn't have it.
    problems, a list, is filled with what was wrong with which field. It holds
    only names from schema and also, never the reply's text, so it can be logged.
    """
    parsed, unfinished = _parse(_reply_text(message))
    parsed = parsed or {}
    data, missing = {}, []
    for field, spec in schema.items():
        data[field], whole = (_clean(parsed[field], spec, exact, also, field, problems)
                              if field in parsed else (None, False))
        if not whole or field == unfinished:
            missing.append(field)
    broke_off = unfinished not in (None, "", *schema) or (unfinished == "" and not missing)
    if exact and (broke_off or _has_extras(parsed, schema)):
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
