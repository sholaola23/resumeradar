"""Read-only Claude review of one pull request, run by resumeradar-claude-review.yml.

It calls the Claude API (Messages API) directly instead of the Claude Code
GitHub Action. Anthropic's monthly API credit on Shola's Max plan covers the
Claude API but not Claude Code, so this keeps reviews on that credit
(support.claude.com/en/articles/17154008, checked 19 Nov 2026).

Claude gets three read-only tools (list, read, search) confined to pr-head/
and .review/ in the workspace. It cannot run commands, write files, reach the
network or post anything. Its final text is written to REVIEW_OUT, and a later
workflow step checks it for secrets and posts it.

Sign-in is workload identity federation: the GitHub Actions OIDC token is
swapped for a short-lived Claude token, so no API key is stored. A fresh
GitHub token is fetched each time the SDK needs one.

Environment:
  ANTHROPIC_FEDERATION_RULE_ID, ANTHROPIC_ORGANIZATION_ID,
  ANTHROPIC_SERVICE_ACCOUNT_ID, ANTHROPIC_WORKSPACE_ID  Console identifiers
  ACTIONS_ID_TOKEN_REQUEST_URL, ACTIONS_ID_TOKEN_REQUEST_TOKEN  set by GitHub
  PR, BASE, HEAD  pull request number and commits
  CHECKLIST  path to the review checklist, REVIEW.md (from the default branch)
  REVIEW_OUT  where to write the review text

Cost (Shola, 24 Nov 2026): a review should cost $0.60 or less. The script
adds up each turn's token usage at Claude Opus 5.6's list prices and, before
each request, estimates what that request's input will cost. max_tokens is set
from what is left under HARD_LIMIT_USD, so even a reply that uses all of it
can't pass the limit. Once SOFT_LIMIT_USD is spent, or reading more would
leave too little for the write-up, tool calls get an error instead of file
contents and Claude is told to write the review. If there isn't room for even
a short reply, nothing more is sent. The estimate assumes the earlier turns
are read from the prompt cache (turns are seconds apart, the cache lasts five
minutes), except after a turn that adds more blocks than the cache looks back
over, which is priced as a full cache write. A miss for any other reason could
still overshoot. A reply thrown away for a schema failure is billed, so it
counts too. The token usage and the estimated cost are printed in the job log,
including when the review fails. The limit code comes from D-Care's reviewer.
"""

import fnmatch
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

import anthropic
from anthropic import WorkloadIdentityCredentials

MODEL = "claude-opus-5-6"
MAX_TURNS = 60
WORKSPACE = Path.cwd().resolve()
ALLOWED_ROOTS = [(WORKSPACE / "pr-head").resolve(), (WORKSPACE / ".review").resolve()]
MAX_READ_LINES = 2000
MAX_TOOL_CHARS = 60_000
MAX_SEARCH_HITS = 200

# Claude Opus 5.6 list prices in US dollars per million tokens (cache writes
# are 5-minute writes, 1.25x input). If the server falls back to another
# model, the log still shows these prices, so the figure is an estimate.
PRICES = {"input": 4.00, "cache_write": 5.00, "cache_read": 0.20, "output": 20.00}
SOFT_LIMIT_USD, HARD_LIMIT_USD = 0.45, 0.60
WRITEUP_TOKENS = 6000  # output kept back for the review itself
MIN_OUTPUT_TOKENS = 1500  # below this a request isn't worth sending
MAX_TURN_TOOL_CHARS = 80_000  # all tool results in one turn together
CHARS_PER_TOKEN = 2.5  # cautious: real text is nearer 3.5 to 4
LIMIT_NOTE = (
    "The cost limit for this review has been reached. Do not call any more tools. "
    "Write the review now from what you have already read and say which changed "
    "files or parts you did not check. If you did not check every changed file, "
    "the verdict must be CHANGES NEEDED, not PASS. End with the verdict line."
)
LIMIT_BANNER = (
    "Note: this review stopped reading at its cost limit, so it says below what it did not check."
)
TURN_CAP = "Not run: this turn's tool output reached its size limit. Ask for less at a time."
TURN_CUT = "\n[output cut: this turn's tool output reached 80,000 characters; call again for the rest]"
TURN_CUT_AT = "\n[output cut: this turn's tool output reached 80,000 characters; call read_file again with offset={offset}]"
# The prompt cache looks back about 20 blocks for an earlier entry. A turn
# that adds more (each tool call and its result is a block) can make the next
# request write the whole prompt again, so the estimate then prices it that
# way, with a little margin. Capping the calls that run keeps reads small
# (found in review on D-Care PR 60).
CACHE_LOOKBACK_BLOCKS = 18
MAX_TURN_CALLS = 8
TOO_MANY = "Not run: at most 8 tool calls per turn. Ask for this one again next turn."
STOPPED = f"Claude review stopped at its ${HARD_LIMIT_USD:.2f} cost limit before it could write a review."
CUT_OFF = f"Claude review was cut off at its ${HARD_LIMIT_USD:.2f} cost limit, so it has no verdict."
REFUSED = "Not run: the cost limit for this review has been reached. Write the review now."

RUNTIME_NOTE = """\
How this review runs (this note overrides anything in the checklist about tools):
- You run on the Claude API with three read-only tools: list_files, read_file and search. They only see `pr-head/` (the change's code at the head commit) and `.review/` (the diff, file list, commits, PR text and earlier reviews). Paths are relative to the workspace, for example `pr-head/app.py` or `.review/diff.patch`.
- There are no subagents. Where the checklist says to run items or verify findings as subagents, do that work yourself with the tools, in the same order: find, then verify each candidate against the code, then write.
- Start by reading `.review/files.txt`, `.review/diff.patch`, `.review/commits.txt`, `.review/previous.txt` and `.review/pr-context.json`.
- Your final message is the review comment. End it with the verdict line exactly as the checklist says, as its own last line, with nothing after it (no code fence, no bold).
"""

TOOLS = [
    {
        "name": "list_files",
        "description": "List files under a directory in pr-head/ or .review/, recursively. Returns workspace-relative paths, one per line.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Directory, e.g. pr-head or pr-head/backend"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "read_file",
        "description": f"Read a text file in pr-head/ or .review/. Returns numbered lines. At most {MAX_READ_LINES} lines per call; use offset to page.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path, e.g. pr-head/app.py"},
                "offset": {"type": "integer", "description": "First line to return, 1-based. Use 1 to start."},
            },
            "required": ["path", "offset"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search",
        "description": f"Search file contents with a Python regular expression under a directory in pr-head/ or .review/. Returns path:line: text, at most {MAX_SEARCH_HITS} hits.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Python regular expression"},
                "path": {"type": "string", "description": "Directory or file to search, e.g. pr-head"},
                "glob": {"type": "string", "description": "Filename glob filter, e.g. *.py; use * for all files"},
            },
            "required": ["pattern", "path", "glob"],
            "additionalProperties": False,
        },
    },
]


def cost_usd(usage: dict) -> float:
    return sum(usage[k] * PRICES[k] for k in PRICES) / 1_000_000


def next_input_usd(cached_tokens: int, new_chars: int, blocks_added: int = 0) -> float:
    """Estimated input cost of the next request: the earlier prompt read from
    cache, plus everything new written to cache at the higher price. If the
    last turn added more blocks than the cache looks back over, the earlier
    prompt is priced as a fresh cache write instead (found on D-Care PR 60)."""
    new_tokens = new_chars / CHARS_PER_TOKEN
    old_price = PRICES["cache_write"] if blocks_added > CACHE_LOOKBACK_BLOCKS else PRICES["cache_read"]
    return (cached_tokens * old_price + new_tokens * PRICES["cache_write"]) / 1_000_000


def output_room(spent: float, next_in: float) -> int:
    """The most output tokens the next request may use without passing the hard limit."""
    return min(64000, int((HARD_LIMIT_USD - spent - next_in) * 1_000_000 / PRICES["output"]))


def send_room(spent: float, next_in: float, cached_tokens: int, reserve: bool) -> int:
    """max_tokens for the next request. With reserve (any turn before the
    limit), enough is kept back for the write-up turn after it: its own
    output, a cache read of the prompt so far and the limit note. That turn
    also re-sends this reply as input, so each token of this reply costs
    output plus a cache write."""
    room = output_room(spent, next_in)
    if not reserve:
        return room
    kept = (
        WRITEUP_TOKENS * PRICES["output"]
        + (cached_tokens + 20_000) * PRICES["cache_read"]
        + 2_000 * PRICES["cache_write"]
    ) / 1_000_000
    left = HARD_LIMIT_USD - spent - next_in - kept
    return min(room, int(left * 1_000_000 / (PRICES["output"] + PRICES["cache_write"])))


def chars_of(content) -> int:
    if isinstance(content, str):
        return len(content)
    return sum(len(json.dumps(b, default=lambda o: getattr(o, "__dict__", str(o)))) for b in content)


def ask_for_review(messages: list) -> None:
    """Add the limit note to the last user message, after a reply that was
    thrown away. Nothing before that message changes, so the cache still holds."""
    last = messages[-1]
    if isinstance(last["content"], str):
        last["content"] = [{"type": "text", "text": last["content"]}]
    last["content"].append({"type": "text", "text": LIMIT_NOTE})


def github_oidc_token() -> str:
    """Fetch a fresh GitHub Actions OIDC token for the Anthropic audience."""
    url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] + "&audience=https://api.anthropic.com"
    req = urllib.request.Request(
        url, headers={"Authorization": "bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]}
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)["value"]


def confine(raw: str) -> Path:
    """Resolve a workspace-relative path and refuse anything outside the allowed roots."""
    path = (WORKSPACE / raw).resolve()
    for root in ALLOWED_ROOTS:
        if path == root or root in path.parents:
            if ".git" in path.relative_to(root).parts:
                raise PermissionError(f"{raw}: git metadata is not readable")
            return path
    raise PermissionError(f"{raw}: outside pr-head/ and .review/")


def rel(path: Path) -> str:
    return str(path.relative_to(WORKSPACE))


def walk(base: Path):
    if base.is_file():
        yield base
        return
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        for name in sorted(filenames):
            p = Path(dirpath) / name
            try:
                confine(rel(p))
            except PermissionError:
                continue
            yield p


def tool_list_files(path: str) -> str:
    base = confine(path)
    if not base.exists():
        return f"{path}: not found"
    return "\n".join(rel(p) for p in walk(base)) or "(empty)"


def tool_read_file(path: str, offset: int) -> str:
    p = confine(path)
    if not p.is_file():
        return f"{path}: not a file"
    data = p.read_bytes()
    if b"\0" in data[:8192]:
        return f"{path}: binary file, not shown"
    lines = data.decode("utf-8", errors="replace").splitlines()
    start = max(offset, 1)
    chunk = lines[start - 1 : start - 1 + MAX_READ_LINES]
    out = "\n".join(f"{start + i}\t{line}" for i, line in enumerate(chunk))
    end = start - 1 + len(chunk)
    if end < len(lines):
        out += f"\n[lines {start}-{end} of {len(lines)}; call again with offset={end + 1}]"
    return out or f"{path}: no lines at offset {offset} (file has {len(lines)} lines)"


def cut_turn_output(text: str, room: int, tool: str) -> str:
    """Cuts a result to fit what is left of this turn's output, at the end of
    a whole line where there is one, and says where to carry on."""
    kept = text[:room]
    end = kept.rfind("\n")
    if end <= 0:
        return kept + TURN_CUT
    kept = kept[:end]
    last = re.match(r"(\d+)\t", kept.rsplit("\n", 1)[-1]) if tool == "read_file" else None
    return kept + (TURN_CUT_AT.format(offset=int(last.group(1)) + 1) if last else TURN_CUT)


def tool_search(pattern: str, path: str, glob: str) -> str:
    try:
        rx = re.compile(pattern)
    except re.error as exc:
        return f"bad pattern: {exc}"
    base = confine(path)
    hits = []
    for p in walk(base):
        if not fnmatch.fnmatch(p.name, glob or "*"):
            continue
        try:
            data = p.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:8192]:
            continue
        for n, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
            if rx.search(line):
                hits.append(f"{rel(p)}:{n}: {line[:300]}")
                if len(hits) >= MAX_SEARCH_HITS:
                    return "\n".join(hits) + f"\n[stopped at {MAX_SEARCH_HITS} hits]"
    return "\n".join(hits) or "no matches"


def run_tool(name: str, args: dict) -> tuple[str, bool]:
    try:
        if name == "list_files":
            out = tool_list_files(args["path"])
        elif name == "read_file":
            out = tool_read_file(args["path"], int(args["offset"]))
        elif name == "search":
            out = tool_search(args["pattern"], args["path"], args["glob"])
        else:
            return f"unknown tool {name}", True
    except (PermissionError, KeyError, ValueError, OSError) as exc:
        return str(exc), True
    if len(out) > MAX_TOOL_CHARS:
        out = out[:MAX_TOOL_CHARS] + "\n[output cut at 60,000 characters; narrow the request]"
    return out, False


def load_checklist(path: str) -> str:
    return Path(path).read_text(encoding="utf-8").strip()


def log_usage(turn: int, usage: dict) -> None:
    print(f"turns={turn} usage={json.dumps(usage)} cost_usd={cost_usd(usage):.4f}", file=sys.stderr)


def main() -> int:
    out_path = Path(os.environ["REVIEW_OUT"])
    out_path.write_text("", encoding="utf-8")
    client = anthropic.Anthropic(
        credentials=WorkloadIdentityCredentials(
            identity_token_provider=github_oidc_token,
            federation_rule_id=os.environ["ANTHROPIC_FEDERATION_RULE_ID"],
            organization_id=os.environ["ANTHROPIC_ORGANIZATION_ID"],
            service_account_id=os.environ["ANTHROPIC_SERVICE_ACCOUNT_ID"],
            workspace_id=os.environ["ANTHROPIC_WORKSPACE_ID"],
        ),
        timeout=900,
    )
    system = load_checklist(os.environ["CHECKLIST"]) + "\n\n" + RUNTIME_NOTE
    messages = [
        {
            "role": "user",
            "content": f"Review this change. pr={os.environ['PR']} base={os.environ['BASE']} head={os.environ['HEAD']}",
        }
    ]
    usage = {"input": 0, "cache_read": 0, "cache_write": 0, "output": 0}
    final = None
    schema_retried = False
    warnings = 0  # requests sent since the cost limit was reached
    turn = 0
    spent = 0.0
    cached_tokens = 0  # prompt size of the last request, which the next one reads from cache
    next_in = next_input_usd(0, len(system) + len(json.dumps(TOOLS)) + chars_of(messages[0]["content"]))
    try:
        for turn in range(1, MAX_TURNS + 1):
            room = send_room(spent, next_in, cached_tokens, reserve=warnings == 0)
            if room < MIN_OUTPUT_TOKENS:
                print(f"hard cost limit ${HARD_LIMIT_USD:.2f}: no room for another reply; stopped without a review", file=sys.stderr)
                out_path.write_text(STOPPED + "\n", encoding="utf-8")
                return 0
            with client.beta.messages.stream(
                model=MODEL,
                max_tokens=room,
                system=system,
                tools=TOOLS,
                messages=messages,
                thinking={"type": "adaptive"},
                output_config={"effort": "high"},
                cache_control={"type": "ephemeral"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                message = stream.get_final_message()
            u = message.usage
            usage["input"] += u.input_tokens or 0
            usage["cache_read"] += u.cache_read_input_tokens or 0
            usage["cache_write"] += u.cache_creation_input_tokens or 0
            usage["output"] += u.output_tokens or 0
            spent = cost_usd(usage)
            cached_tokens = (u.input_tokens or 0) + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0)
            if message.stop_reason == "schema_enforcement_failed":
                # A tool call never matched its strict schema. The API says to
                # discard the whole response and send the same request again.
                if schema_retried:
                    print("a tool call failed its schema twice; stopped without a review", file=sys.stderr)
                    break
                schema_retried = True
                print("a tool call failed its schema; sending the request again", file=sys.stderr)
                next_in = next_input_usd(cached_tokens, 0)
                if warnings == 0 and send_room(spent, next_in, cached_tokens, reserve=True) < MIN_OUTPUT_TOKENS:
                    # Too little left to keep reading, but the write-up still fits.
                    ask_for_review(messages)
                    warnings = 1
                    next_in = next_input_usd(cached_tokens, len(LIMIT_NOTE))
                continue
            if message.stop_reason == "max_tokens" and warnings == 0:
                # The cost limit cut this reply short. Drop it (it can end in
                # half a tool call) and use the money kept back for the write-up.
                print(f"reply cut off at ${spent:.4f}; asking for the review", file=sys.stderr)
                ask_for_review(messages)
                warnings = 1
                next_in = next_input_usd(cached_tokens, len(LIMIT_NOTE))
                continue
            messages.append({"role": "assistant", "content": message.content})
            if message.stop_reason != "tool_use":
                final = message
                break
            if warnings >= 2:
                print("Claude kept calling tools after the cost limit; stopped without a review", file=sys.stderr)
                out_path.write_text(STOPPED + "\n", encoding="utf-8")
                return 0
            calls = [b for b in message.content if b.type == "tool_use"]
            limited = warnings > 0 or spent >= SOFT_LIMIT_USD
            results = []
            if not limited:
                used = 0
                for i, block in enumerate(calls):
                    if i >= MAX_TURN_CALLS:
                        text, is_error = TOO_MANY, True
                    elif used >= MAX_TURN_TOOL_CHARS:
                        text, is_error = TURN_CAP, True
                    else:
                        text, is_error = run_tool(block.name, dict(block.input))
                        if len(text) > MAX_TURN_TOOL_CHARS - used:
                            text = cut_turn_output(text, MAX_TURN_TOOL_CHARS - used, block.name)
                        used += len(text)
                    results.append(
                        {"type": "tool_result", "tool_use_id": block.id, "content": text, "is_error": is_error}
                    )
                new_chars = chars_of(results) + (u.output_tokens or 0) * CHARS_PER_TOKEN
                blocks = len(message.content) + len(results)
                if send_room(spent, next_input_usd(cached_tokens, new_chars, blocks), cached_tokens, reserve=True) < MIN_OUTPUT_TOKENS:
                    # Reading this much would leave too little for the write-up.
                    limited = True
            if limited:
                results = [
                    {"type": "tool_result", "tool_use_id": b.id, "content": REFUSED, "is_error": True} for b in calls
                ]
                if warnings == 0:
                    # Same tools and tool_choice as before, so the cached prefix holds.
                    print(f"soft cost limit reached at ${spent:.4f}; asking for the review", file=sys.stderr)
                    results.append({"type": "text", "text": LIMIT_NOTE})
                warnings += 1
            next_in = next_input_usd(
                cached_tokens, chars_of(results) + (u.output_tokens or 0) * CHARS_PER_TOKEN, len(message.content) + len(results)
            )
            messages.append({"role": "user", "content": results})
    finally:
        log_usage(turn, usage)
    if final is None:
        print(f"stopped after {turn} turns without a final answer", file=sys.stderr)
        return 0
    print(f"stop_reason={final.stop_reason} model={final.model}", file=sys.stderr)
    if final.stop_reason == "refusal":
        return 0
    text = "\n\n".join(b.text for b in final.content if b.type == "text").strip()
    if final.stop_reason == "max_tokens":
        # Last line on purpose: a cut review must never end in a verdict.
        text = (text + "\n\n" + CUT_OFF).strip()
    if text and warnings:
        text = LIMIT_BANNER + "\n\n" + text
    out_path.write_text(text + "\n" if text else "", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
