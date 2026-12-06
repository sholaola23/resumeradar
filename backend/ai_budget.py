"""
AI Budget Guardrail for ResumeRadar.

Dual daily guardrail for Claude API spend:
  1. Primary: estimated cost cap (USD) based on actual token usage
  2. Fallback: raw call count cap

Every Claude call goes through billed_create(). Before the request is sent it
reserves the call's worst-case cost (prompt bytes as input tokens, max_tokens
as output) in one atomic Redis step, and refuses the call if that would take
the day past either cap. So concurrent requests cannot all slip in under the
cap together, and estimated spend never passes the limit. After the reply,
the reservation is trued up from the reply's real token counts. A call that
fails in a way that may still be billed (a timeout, a dropped connection, a
500) keeps its full reservation.

Fails closed: a Redis error refuses the call, and so does having no Redis
client at all when Redis is expected (REDIS_URL or Render's RENDER is set).
Only a local run with neither set lets calls through uncounted.

Redis keys:
    resumeradar:ai_cost:{YYYY-MM-DD}    — accumulated USD cost (float as string)
    resumeradar:ai_budget:{YYYY-MM-DD}  — call count (integer)
TTL: 86400 (auto-expires at end of day)
"""

import logging
import math
import os
from datetime import datetime, timezone

from anthropic import APIStatusError

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_COST_PREFIX = "resumeradar:ai_cost:"
_BUDGET_PREFIX = "resumeradar:ai_budget:"
_DAY_TTL = 86400  # 24 hours

# Per-model pricing (USD per million tokens) — (input, output)
_PRICING = {
    "claude-haiku-4-5-20251001": (1.00, 5.00),
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-opus-5": (5.00, 25.00),
    "claude-opus-4-7": (5.00, 25.00),
}
# Conservative default if model is unknown (falls back to Sonnet rate so the
# daily cap fires sooner rather than later — better to over-protect spend).
_DEFAULT_PRICING = (3.00, 15.00)

BUDGET_EXCEEDED_MESSAGE = (
    "This tool is temporarily unavailable due to high demand. "
    "Please try again later."
)

# ---------------------------------------------------------------------------
# Module-level Redis reference (set via init())
# ---------------------------------------------------------------------------
_redis = None


def init(redis_client):
    """Initialize budget module with the app's Redis client. Call once at startup."""
    global _redis
    _redis = redis_client


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _today_key():
    """UTC date string for today's key suffix."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


# Used when AI_DAILY_COST_LIMIT_USD is missing or unreadable. It matches the
# value set on Render, so a lost env var never raises the cap.
_FALLBACK_COST_LIMIT = 5.00


def _get_cost_limit():
    """Daily cost limit in USD, from AI_DAILY_COST_LIMIT_USD (5.00 on Render).
    Falls back to 5.00 when unset, unreadable, negative or not a finite number
    ("inf" or "nan" would otherwise switch the cap off)."""
    try:
        limit = float(os.getenv("AI_DAILY_COST_LIMIT_USD", ""))
    except (ValueError, TypeError):
        return _FALLBACK_COST_LIMIT
    if not math.isfinite(limit) or limit < 0:
        return _FALLBACK_COST_LIMIT
    return limit


def _get_call_limit():
    """Daily call count limit, from AI_DAILY_CALL_LIMIT. Falls back to 5000
    when unset or invalid."""
    try:
        return int(os.getenv("AI_DAILY_CALL_LIMIT", "5000"))
    except (ValueError, TypeError):
        return 5000


def _redis_expected():
    """True where a budget store must exist: Redis is configured, or this is
    Render. With no client there, calls are refused, not let through."""
    return bool(os.getenv("REDIS_URL") or os.getenv("RENDER"))


def _estimate_cost(input_tokens, output_tokens, model=None):
    """Estimate USD cost from token counts using the model's actual pricing."""
    inp_rate, out_rate = _PRICING.get(model, _DEFAULT_PRICING)
    inp = (input_tokens or 0) / 1_000_000 * inp_rate
    out = (output_tokens or 0) / 1_000_000 * out_rate
    return inp + out


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def spent_fraction():
    """
    Fraction of today's COST budget consumed (0.0 → 1.0+).

    Drives tiered degradation (e.g. free scans drop from Sonnet to Haiku
    past a threshold) — cost only, deliberately not the call-count limit:
    switching to a cheaper model saves money but not calls, so the call
    cap is no useful signal here.

    Returns 0.0 when Redis was never configured; 1.0 on Redis errors
    (the same fail-closed posture as reserve).
    """
    try:
        if not _redis:
            return 0.0
        cost_raw = _redis.get(f"{_COST_PREFIX}{_today_key()}")
        current_cost = float(cost_raw) if cost_raw is not None else 0.0
        limit = _get_cost_limit()
        if limit <= 0:
            return 1.0
        return current_cost / limit
    except Exception as e:
        logging.warning(f"ai_budget spent_fraction redis error, failing closed: {type(e).__name__}")
        return 1.0


# Reserve atomically: refuse if the worst case would pass either cap,
# otherwise add it to today's cost and count. Returns 1 if reserved.
_RESERVE_SCRIPT = """
local cost = tonumber(redis.call('GET', KEYS[1]) or '0')
local calls = tonumber(redis.call('GET', KEYS[2]) or '0')
if cost + tonumber(ARGV[1]) > tonumber(ARGV[2]) or calls + 1 > tonumber(ARGV[3]) then
  return 0
end
redis.call('INCRBYFLOAT', KEYS[1], ARGV[1])
redis.call('EXPIRE', KEYS[1], ARGV[4])
redis.call('INCR', KEYS[2])
redis.call('EXPIRE', KEYS[2], ARGV[4])
return 1
"""

# Add a (possibly negative) amount to a day's cost, never going below zero.
_ADJUST_SCRIPT = """
if redis.call('EXISTS', KEYS[1]) == 0 then return 0 end
local v = tonumber(redis.call('INCRBYFLOAT', KEYS[1], ARGV[1]))
if v < 0 then redis.call('SET', KEYS[1], '0', 'KEEPTTL') end
return 1
"""

# A few tokens for the message framing around the prompt text.
_FRAMING_TOKENS = 50


class Reservation:
    """A call's reserved worst-case cost. day is None when nothing was
    counted (no Redis on a local run), so settling it does nothing."""

    def __init__(self, day, model, cost):
        self.day = day
        self.model = model
        self.cost = cost


def _worst_case_cost(model, prompt, max_tokens):
    # A token is at least one byte of UTF-8, so the byte length is an upper
    # bound on input tokens; max_tokens bounds the output (thinking included).
    input_bound = len((prompt or "").encode("utf-8")) + _FRAMING_TOKENS
    return _estimate_cost(input_bound, max_tokens or 0, model)


def reserve(model, prompt, max_tokens):
    """
    Reserve a call's worst-case cost before it is sent.

    Returns a Reservation, or None if the call would take the day past the
    cost or call cap. Fails closed: None on a Redis error, and None when no
    Redis client exists but one is expected (_redis_expected()).
    """
    cost = _worst_case_cost(model, prompt, max_tokens)
    if not _redis:
        if _redis_expected():
            logging.warning("ai_budget: no Redis client where one is expected, failing closed")
            return None
        return Reservation(None, model, cost)
    try:
        today = _today_key()
        ok = _redis.eval(
            _RESERVE_SCRIPT, 2,
            f"{_COST_PREFIX}{today}", f"{_BUDGET_PREFIX}{today}",
            repr(cost), repr(_get_cost_limit()), str(_get_call_limit()), str(_DAY_TTL),
        )
        return Reservation(today, model, cost) if int(ok) == 1 else None
    except Exception as e:
        logging.warning(f"ai_budget reserve redis error, failing closed: {type(e).__name__}")
        return None


def _adjust(reservation, amount):
    if reservation is None or reservation.day is None or not _redis or amount == 0:
        return
    try:
        _redis.eval(_ADJUST_SCRIPT, 1, f"{_COST_PREFIX}{reservation.day}", repr(amount))
    except Exception:
        pass  # Keeps the larger reserved figure: errs towards less spend.


def settle(reservation, input_tokens, output_tokens):
    """True up a reservation from the reply's real token counts. If the
    counts are missing, the reserved worst case stays."""
    if input_tokens is None and output_tokens is None:
        return
    actual = _estimate_cost(input_tokens or 0, output_tokens or 0, reservation.model)
    _adjust(reservation, actual - reservation.cost)


def release(reservation):
    """Give back a reservation's cost for a request the API turned away
    unprocessed. The call still counts towards the call cap."""
    _adjust(reservation, -reservation.cost)


def _turned_away_unbilled(error):
    """A request the API refused without generating anything: a 4xx (bad
    request, auth, rate limit) or 529 overloaded. Timeouts, dropped
    connections and 500s may still have been processed, so they are not."""
    status = getattr(error, "status_code", None)
    return isinstance(error, APIStatusError) and isinstance(status, int) and (
        400 <= status < 500 or status == 529)


def billed_create(client, *, model, max_tokens, messages, **kwargs):
    """
    Send one Claude request inside the daily budget.

    Returns the reply, or None when the budget is spent (or cannot be
    checked). Exceptions from the request are re-raised after the
    reservation is settled. The client must not retry on its own
    (ai_analyzer.make_client sets max_retries=0), or a retry would be a
    second billed request this reservation does not cover.
    """
    prompt = "".join(m.get("content", "") for m in messages
                     if isinstance(m.get("content"), str))
    reservation = reserve(model, prompt, max_tokens)
    if reservation is None:
        return None
    try:
        message = client.messages.create(
            model=model, max_tokens=max_tokens, messages=messages, **kwargs)
    except Exception as e:
        if _turned_away_unbilled(e):
            release(reservation)
        raise
    usage = getattr(message, "usage", None)
    settle(reservation,
           getattr(usage, "input_tokens", None) if usage else None,
           getattr(usage, "output_tokens", None) if usage else None)
    return message


def get_daily_usage():
    """
    Return today's usage stats.

    Returns:
        dict with calls, estimated_cost_usd, cost_limit, call_limit
    """
    try:
        if not _redis:
            return {"calls": 0, "estimated_cost_usd": 0.0,
                    "cost_limit": _get_cost_limit(), "call_limit": _get_call_limit()}

        today = _today_key()
        cost_raw = _redis.get(f"{_COST_PREFIX}{today}")
        count_raw = _redis.get(f"{_BUDGET_PREFIX}{today}")

        return {
            "calls": int(count_raw) if count_raw else 0,
            "estimated_cost_usd": round(float(cost_raw), 4) if cost_raw else 0.0,
            "cost_limit": _get_cost_limit(),
            "call_limit": _get_call_limit(),
        }
    except Exception:
        return {"calls": 0, "estimated_cost_usd": 0.0,
                "cost_limit": _get_cost_limit(), "call_limit": _get_call_limit()}
