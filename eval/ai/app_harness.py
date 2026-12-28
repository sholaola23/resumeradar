"""Run ResumeRadar's real AI entry points, with only the transport swapped.

The eval sends its requests through the Message Batches API, so it cannot let
the app call Claude itself. Instead, for each case:

1. capture(): runs the real entry point (get_ai_suggestions or
   generate_cover_letter) with ai_budget.billed_create replaced by a stub that
   records the request the app built (model, max_tokens, messages, thinking)
   and sends nothing.
2. The runner sends that exact request in a batch.
3. replay(): runs the same entry point again with billed_create returning the
   batch reply, so the app's own parsing, repair and clean-up produce the
   output a user would see.

Everything else is the app's own code: keyword_engine builds the scan's
keyword results the way /api/scan does, and ai_analyzer builds the prompt.
Redis is not configured, so the 1-hour cache is a miss and the budget reports
0% spent (the free scan stays on MODEL_FREE, not the economy model).
"""
import contextlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend import ai_analyzer, ai_budget  # noqa: E402
from backend import keyword_engine as engine  # noqa: E402

FLOWS = ("scan-suggestions", "cover-letter")
# The entry points return early without a key. This placeholder only gets
# them past that check: billed_create is stubbed, so it is never sent.
_PLACEHOLDER_KEY = "eval-placeholder-never-sent"


def keyword_results(case):
    """The scan's keyword results, built as /api/scan builds them."""
    cv, jd = case["cv_text"], case["job_text"]
    results = engine.calculate_match(engine.extract_keywords_from_text(cv),
                                     engine.extract_keywords_from_text(jd, strict=True))
    results["priority_recommendations"] = engine.analyze_requirements(cv, jd, results)
    return results


@contextlib.contextmanager
def _patched(billed_create):
    saved_key = os.environ.get("ANTHROPIC_API_KEY")
    saved_create, saved_fraction = ai_budget.billed_create, ai_budget.spent_fraction
    os.environ["ANTHROPIC_API_KEY"] = _PLACEHOLDER_KEY
    ai_budget.billed_create = billed_create
    ai_budget.spent_fraction = lambda: 0.0
    try:
        yield
    finally:
        ai_budget.billed_create, ai_budget.spent_fraction = saved_create, saved_fraction
        if saved_key is None:
            os.environ.pop("ANTHROPIC_API_KEY", None)
        else:
            os.environ["ANTHROPIC_API_KEY"] = saved_key


def _call(flow, case, kw):
    if flow == "scan-suggestions":
        return ai_analyzer.get_ai_suggestions(case["cv_text"], case["job_text"], kw)
    if flow == "cover-letter":
        return ai_analyzer.generate_cover_letter(case["cv_text"], case["job_text"])
    raise ValueError(flow)


def capture(flow, case, kw=None):
    """The Messages API params the app would send for this case."""
    seen = []

    def stub(client, *, model, max_tokens, messages, **kwargs):
        params = {"model": model, "max_tokens": max_tokens, "messages": messages}
        params.update(kwargs.pop("extra_body", {}) or {})
        params.update(kwargs)
        seen.append(params)
        return None  # as if the budget were spent: the app returns its fallback

    with _patched(stub):
        _call(flow, case, kw if kw is not None else keyword_results(case))
    if len(seen) != 1:
        raise RuntimeError(f"{flow}: expected one Claude request, saw {len(seen)}")
    return seen[0]


def replay(flow, case, message, kw=None):
    """The output the app gives the user when Claude replies with `message`."""
    calls = []

    def stub(client, **params):
        calls.append(params)
        return message

    with _patched(stub):
        out = _call(flow, case, kw if kw is not None else keyword_results(case))
    if len(calls) != 1:
        raise RuntimeError(f"{flow}: replay made {len(calls)} requests")
    if isinstance(out, dict):
        out.pop(ai_analyzer.FROM_CACHE, None)
    return out
