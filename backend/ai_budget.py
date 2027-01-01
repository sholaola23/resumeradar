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
    resumeradar:ai_inflight:{YYYY-MM-DD} — reserved cost of calls still running
TTL: 86400 (auto-expires at end of day)
"""

import logging
import math
import os
import threading
import time
from datetime import datetime, timezone

from anthropic import APIStatusError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_COST_PREFIX = "resumeradar:ai_cost:"
_BUDGET_PREFIX = "resumeradar:ai_budget:"
_INFLIGHT_PREFIX = "resumeradar:ai_inflight:"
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

# What a visitor is told when billed_create() returns None. The first is only
# true once the day's budget is spent; every other refusal clears in minutes.
BUDGET_EXCEEDED_MESSAGE = (
    "ResumeRadar's free AI allowance for today has been used up. "
    "Please try again tomorrow."
)
AI_UNAVAILABLE_MESSAGE = (
    "The AI tools aren't available right now. "
    "Please try again in a few minutes."
)
REFUSED_MESSAGES = (BUDGET_EXCEEDED_MESSAGE, AI_UNAVAILABLE_MESSAGE)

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


# The clinic pool (backend/clinic.py) has its own daily ceiling, so a busy
# workshop can't spend the public budget, and the public cap is unchanged.
# It can never be set above this, whatever the env var says.
_CLINIC_MAX_COST_LIMIT = 10.00
# Used when CLINIC_DAILY_COST_LIMIT_USD is missing or unreadable.
_CLINIC_FALLBACK_COST_LIMIT = 3.00


def _read_usd(name):
    """A non-negative, finite USD amount from env var name, or None."""
    try:
        value = float(os.getenv(name, ""))
    except (ValueError, TypeError):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return value


def _get_clinic_cost_limit(now=None):
    """Clinic pool's daily cost limit in USD. CLINIC_PEAK_COST_LIMIT_USD
    applies until CLINIC_PEAK_UNTIL (ISO 8601 time), then
    CLINIC_DAILY_COST_LIMIT_USD (3.00 if unset or unreadable). Never above
    _CLINIC_MAX_COST_LIMIT."""
    limit = _read_usd("CLINIC_DAILY_COST_LIMIT_USD")
    if limit is None:
        limit = _CLINIC_FALLBACK_COST_LIMIT
    peak = _read_usd("CLINIC_PEAK_COST_LIMIT_USD")
    if peak is not None:
        try:
            until = datetime.fromisoformat(os.getenv("CLINIC_PEAK_UNTIL", "").strip())
            if until.tzinfo is None:
                until = until.replace(tzinfo=timezone.utc)
            if (now or datetime.now(timezone.utc)) < until:
                limit = peak
        except ValueError:
            pass
    return min(limit, _CLINIC_MAX_COST_LIMIT)


class Pool:
    """A daily budget: its Redis keys and its cost and call limits."""

    def __init__(self, cost_prefix, budget_prefix, inflight_prefix, cost_limit, call_limit):
        self.cost_prefix = cost_prefix
        self.budget_prefix = budget_prefix
        self.inflight_prefix = inflight_prefix
        self.cost_limit = cost_limit
        self.call_limit = call_limit


# The lambdas look the limit functions up at call time, so tests can patch them.
PUBLIC = Pool(_COST_PREFIX, _BUDGET_PREFIX, _INFLIGHT_PREFIX,
              lambda: _get_cost_limit(), lambda: _get_call_limit())
CLINIC = Pool("resumeradar:clinic_ai_cost:", "resumeradar:clinic_ai_budget:",
              "resumeradar:clinic_ai_inflight:",
              lambda: _get_clinic_cost_limit(), lambda: 2000)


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
def spent_fraction(pool=PUBLIC):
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
        if _redis_down():
            return 1.0
        today = _today_key()
        cost_raw, inflight_raw = _redis.mget(f"{pool.cost_prefix}{today}", f"{pool.inflight_prefix}{today}")
        # Leave out calls still running: their worst-case reservations would
        # switch scans to the economy model while little has been spent.
        current_cost = max(0.0, float(cost_raw or 0) - float(inflight_raw or 0))
        limit = pool.cost_limit()
        if limit <= 0:
            return 1.0
        return current_cost / limit
    except Exception as e:
        _mark_down(e)
        logging.warning(f"ai_budget spent_fraction redis error, failing closed: {type(e).__name__}")
        return 1.0


# Reserve atomically: refuse if the worst case would pass either cap,
# otherwise add it to today's cost and count, and to the in-flight total
# (reservations not yet settled). Returns 1 if reserved, 0 if the day's budget
# is spent, and -1 if the call would fit once the calls now running are settled.
# KEYS[4] lasts as long as a call can run: without it, what the third key holds
# was left behind by a worker that died, and nothing will settle it.
_RESERVE_SCRIPT = """
local cost = tonumber(redis.call('GET', KEYS[1]) or '0')
local calls = tonumber(redis.call('GET', KEYS[2]) or '0')
if cost + tonumber(ARGV[1]) > tonumber(ARGV[2]) or calls + 1 > tonumber(ARGV[3]) then
  local running = tonumber(redis.call('GET', KEYS[3]) or '0')
  if redis.call('EXISTS', KEYS[4]) == 1 and cost - running + tonumber(ARGV[1]) <= tonumber(ARGV[2]) and calls + 1 <= tonumber(ARGV[3]) then
    return -1
  end
  return 0
end
redis.call('INCRBYFLOAT', KEYS[1], ARGV[1])
redis.call('EXPIRE', KEYS[1], ARGV[4])
redis.call('INCR', KEYS[2])
redis.call('EXPIRE', KEYS[2], ARGV[4])
redis.call('INCRBYFLOAT', KEYS[3], ARGV[1])
redis.call('EXPIRE', KEYS[3], ARGV[4])
redis.call('SET', KEYS[4], '1', 'EX', ARGV[5])
return 1
"""

# Close a reservation: add ARGV[1] (final cost minus reserved, so usually
# negative) to the day's cost and take ARGV[2] (the reserved amount) off the
# in-flight total. Neither goes below zero.
_FINISH_SCRIPT = """
for i = 1, 2 do
  if redis.call('EXISTS', KEYS[i]) == 1 then
    local delta = (i == 1) and ARGV[1] or ('-' .. ARGV[2])
    if tonumber(redis.call('INCRBYFLOAT', KEYS[i], delta)) < 0 then
      redis.call('SET', KEYS[i], '0', 'KEEPTTL')
    end
  end
end
return 1
"""

# A few tokens for the message framing around the prompt text.
_FRAMING_TOKENS = 50

# After a Redis connection error, refuse at once for this long instead of
# waiting out a connect timeout on every request.
_DOWN_BACKOFF_SECONDS = 5.0
_down_until = 0.0


class Reservation:
    """A call's reserved worst-case cost. day is None when nothing was
    counted (no Redis on a local run), so finishing it does nothing."""

    def __init__(self, day, model, cost, pool=PUBLIC):
        self.day = day
        self.model = model
        self.cost = cost
        self.pool = pool


def _worst_case_cost(model, prompt, max_tokens):
    # A token is at least one byte of UTF-8, so the byte length is an upper
    # bound on input tokens; max_tokens bounds the output (thinking included).
    input_bound = len((prompt or "").encode("utf-8")) + _FRAMING_TOKENS
    return _estimate_cost(input_bound, max_tokens or 0, model)


def _redis_down():
    return time.monotonic() < _down_until


def _mark_down(error):
    global _down_until
    if isinstance(error, (RedisConnectionError, RedisTimeoutError)):
        _down_until = time.monotonic() + _DOWN_BACKOFF_SECONDS


_LONGEST_CALL = 120  # seconds: make_client() times out at 60, and gunicorn kills a worker at 120


def _running_key(pool, day):
    return f"{pool.inflight_prefix}recent:{day}"


# Whether this thread's last refusal was because the day's budget is spent.
_last_refusal = threading.local()


def refused_message():
    """What to tell the visitor when billed_create() has just returned None.
    Call it from the same thread, before another AI call."""
    return BUDGET_EXCEEDED_MESSAGE if getattr(_last_refusal, "spent", False) else AI_UNAVAILABLE_MESSAGE


def reserve(model, prompt, max_tokens, pool=PUBLIC):
    """
    Reserve a call's worst-case cost before it is sent.

    Returns a Reservation, or None if the call would take the day past the
    cost or call cap. Fails closed: None on a Redis error, and None when no
    Redis client exists but one is expected (_redis_expected()).
    """
    _last_refusal.spent = False
    cost = _worst_case_cost(model, prompt, max_tokens)
    if not _redis:
        if _redis_expected():
            logging.warning("ai_budget: no Redis client where one is expected, failing closed")
            return None
        return Reservation(None, model, cost, pool)
    if _redis_down():
        return None
    try:
        today = _today_key()
        ok = _redis.eval(
            _RESERVE_SCRIPT, 4,
            f"{pool.cost_prefix}{today}", f"{pool.budget_prefix}{today}", f"{pool.inflight_prefix}{today}",
            _running_key(pool, today),
            repr(cost), repr(pool.cost_limit()), str(pool.call_limit()), str(_DAY_TTL), str(_LONGEST_CALL),
        )
        _last_refusal.spent = int(ok) == 0
        return Reservation(today, model, cost, pool) if int(ok) == 1 else None
    except Exception as e:
        _mark_down(e)
        logging.warning(f"ai_budget reserve redis error, failing closed: {type(e).__name__}")
        return None


def _finish(reservation, final_cost):
    """Close a reservation at final_cost. On a Redis error the reserved
    figure stays in the day's cost: errs towards less spend."""
    if reservation is None or reservation.day is None or not _redis:
        return
    try:
        _redis.eval(_FINISH_SCRIPT, 2,
                    f"{reservation.pool.cost_prefix}{reservation.day}",
                    f"{reservation.pool.inflight_prefix}{reservation.day}",
                    repr(final_cost - reservation.cost), repr(reservation.cost))
    except Exception as e:
        _mark_down(e)


def settle(reservation, input_tokens, output_tokens):
    """True up a reservation from the reply's real token counts. If the
    counts are missing, the reserved worst case stays."""
    if input_tokens is None and output_tokens is None:
        _finish(reservation, reservation.cost)
        return
    _finish(reservation, _estimate_cost(input_tokens or 0, output_tokens or 0, reservation.model))


def release(reservation):
    """Give back a reservation's cost for a request the API turned away
    unprocessed. The call still counts towards the call cap."""
    _finish(reservation, 0.0)


def turned_away_unbilled(error):
    """A request the API refused without generating anything: a 4xx (bad
    request, auth, rate limit) or 529 overloaded. Timeouts, dropped
    connections and 500s may still have been processed, so they are not."""
    status = getattr(error, "status_code", None)
    return isinstance(error, APIStatusError) and isinstance(status, int) and (
        400 <= status < 500 or status == 529)


def _worth_retrying(error):
    """Busy signals (429 rate limit, 529 overloaded): unbilled, and likely
    to work a moment later."""
    return isinstance(error, APIStatusError) and getattr(error, "status_code", None) in (429, 529)


# One retry after a busy signal, as the SDK's own retry used to give.
_RETRY_DELAY_SECONDS = 1.0


def billed_create(client, *, model, max_tokens, messages, pool=PUBLIC, **kwargs):
    """
    Send one Claude request inside the daily budget.

    Returns the reply, or None when the budget is spent (or cannot be
    checked): refused_message() says which. Exceptions from the request are
    re-raised once the reservation is closed. The client must not retry on its own
    (ai_analyzer.make_client sets max_retries=0), or a retry would be a
    billed request no reservation covers. This function retries once
    itself after a 429 or 529, with a fresh reservation. pool is the daily
    budget the call counts against (PUBLIC unless it is a clinic call).
    """
    prompt = "".join(m.get("content", "") for m in messages
                     if isinstance(m.get("content"), str))
    for attempt in range(2):
        reservation = reserve(model, prompt, max_tokens, pool)
        if reservation is None:
            return None
        try:
            message = client.messages.create(
                model=model, max_tokens=max_tokens, messages=messages, **kwargs)
        except Exception as e:
            if turned_away_unbilled(e):
                release(reservation)
                if attempt == 0 and _worth_retrying(e):
                    time.sleep(_RETRY_DELAY_SECONDS)
                    continue
            else:
                _finish(reservation, reservation.cost)  # may be billed in full
            raise
        usage = getattr(message, "usage", None)
        settle(reservation,
               getattr(usage, "input_tokens", None) if usage else None,
               getattr(usage, "output_tokens", None) if usage else None)
        return message


def get_daily_usage(pool=PUBLIC):
    """
    Return today's usage stats.

    Returns:
        dict with calls, estimated_cost_usd, cost_limit, call_limit
    """
    try:
        if not _redis:
            return {"calls": 0, "estimated_cost_usd": 0.0,
                    "cost_limit": pool.cost_limit(), "call_limit": pool.call_limit()}

        today = _today_key()
        cost_raw = _redis.get(f"{pool.cost_prefix}{today}")
        count_raw = _redis.get(f"{pool.budget_prefix}{today}")

        return {
            "calls": int(count_raw) if count_raw else 0,
            "estimated_cost_usd": round(float(cost_raw), 4) if cost_raw else 0.0,
            "cost_limit": pool.cost_limit(),
            "call_limit": pool.call_limit(),
        }
    except Exception:
        return {"calls": 0, "estimated_cost_usd": 0.0,
                "cost_limit": pool.cost_limit(), "call_limit": pool.call_limit()}
