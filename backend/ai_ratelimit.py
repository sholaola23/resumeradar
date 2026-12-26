"""
In-handler daily rate limiting for AI tools.

Replaces static Flask-Limiter decorator limits so that bundle users
can bypass the daily IP cap while still being subject to burst limits.

Counts with an atomic INCR + EXPIRE pipeline and gives back with a Lua script,
so a counter never exists without an expiry.
All date keys use UTC.

Redis key: resumeradar:ratelimit:{tool}:{ip}:{YYYY-MM-DD-UTC}
Expires at the end of its UTC day, so never later than 24 hours after first use.
"""

from datetime import datetime, timedelta, timezone

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_RL_PREFIX = "resumeradar:ratelimit:"

# Tool-specific daily limits, per visitor. Callers pass app._client_ip(), the
# real visitor (CF-Connecting-IP only when the request came from Cloudflare),
# never request.remote_addr, which behind Cloudflare is a rotating edge IP.
# The free tools' numbers were set on 27 Nov 2026 from a week of usage (3
# cover letters, 0 bullets, 0 summaries in ~114 scans). They sit above normal
# use so a few people sharing one address under carrier NAT are not locked
# out; ai_budget's daily cost cap remains the spend backstop.
# "cv_generate" is shared by all three CV-builder generate routes so the cap
# can't be sidestepped by rotating between them. It is set well above real
# usage (including Sprint-plan users) — its job is to bound runaway spend,
# not to ration normal use.
# "scan" counts only scans that call Claude (cache hits are free), and past it
# a scan still returns in full, without the AI advice. A scan of ordinary
# English text costs about 2 cents and at most about 4, so 50 is about $1 and
# at most about $2 of the $5 day: below the $3 point where everyone drops to
# the economy model. Other text can cost more; ai_budget's cap is the guarantee.
# It is also more than twice what the whole site used on a normal day in Dec
# 2026, which leaves room for a campus or mobile network behind one address.
DAILY_LIMITS = {
    "scan": 50,
    "cover_letter": 5,
    "enhance_bullet": 10,
    "generate_summary": 5,
    # 50, not a tighter number, because even the true client IP is shared under
    # carrier NAT — a large share of our Nigerian traffic sits behind CGNAT, so
    # a whole pool can share one address. This still cuts the abuse ceiling from
    # ~360/day (burst limit alone) to 50 without risking a shared-IP lockout.
    "cv_generate": 50,
}

# ---------------------------------------------------------------------------
# Module-level Redis reference (set via init())
# ---------------------------------------------------------------------------
_redis = None


def init(redis_client):
    """Initialize rate limit module with the app's Redis client. Call once at startup."""
    global _redis
    _redis = redis_client


def _seconds_left_today(now):
    """Whole seconds until midnight UTC, at least 1. Counting to a fixed time
    means a later use never extends the counter's life."""
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((midnight - now).total_seconds()))


def check_and_increment(tool_name, ip_address):
    """
    Check if the IP is under the daily limit for this tool. If yes, increment
    the counter atomically and return a truthy use to pass to release().
    If over limit, return False.

    Args:
        tool_name: one of DAILY_LIMITS keys
        ip_address: client IP string

    Returns:
        The counted key (str) if under limit, False if limit exceeded, and
        True if nothing was counted: Redis unavailable (fail-open; the daily
        AI budget in ai_budget is the spend guard) or an unknown tool.
    """
    try:
        if not _redis:
            return True

        limit = DAILY_LIMITS.get(tool_name)
        if limit is None:
            return True  # Unknown tool, no limit

        now = datetime.now(timezone.utc)
        key = f"{_RL_PREFIX}{tool_name}:{ip_address}:{now:%Y-%m-%d}"

        # Check current count first
        current = _redis.get(key)
        if current is not None and int(current) >= limit:
            return False

        # Atomic increment + set TTL
        pipe = _redis.pipeline(transaction=True)
        pipe.incr(key)
        pipe.expire(key, _seconds_left_today(now))
        results = pipe.execute()

        # After increment, check if we just crossed the limit
        new_count = results[0]  # INCR returns the new value
        if new_count > limit:
            release(key)  # refused, so it doesn't count
            return False

        return key
    except Exception:
        return True  # Fail-open


# One step, because a key can expire between a separate read and DECR, and DECR
# would then recreate it, visitor address and all, with no expiry.
_RELEASE_SCRIPT = """
if tonumber(redis.call('GET', KEYS[1]) or '0') > 0 then
  return redis.call('DECR', KEYS[1])
end
return 0
"""


def release(use):
    """
    Give back one use counted by check_and_increment, for a request that
    produced no result (a Claude error, or the daily AI budget being spent)
    or was answered from the cache without a Claude call. Takes the value
    check_and_increment returned, so a request that starts before midnight
    UTC and ends after it gives the use back to the day it was counted on.
    Does nothing for a use that counted nothing. Never goes below zero.
    Errors are swallowed: at worst the visitor keeps the count.
    """
    try:
        if not _redis or not isinstance(use, str):
            return
        _redis.eval(_RELEASE_SCRIPT, 1, use)
    except Exception:
        pass


def get_remaining(tool_name, ip_address):
    """
    Return how many requests remain for this IP/tool today.

    Returns:
        int remaining, or the full limit if Redis unavailable.
    """
    try:
        limit = DAILY_LIMITS.get(tool_name, 0)
        if not _redis:
            return limit

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        key = f"{_RL_PREFIX}{tool_name}:{ip_address}:{today}"

        current = _redis.get(key)
        if current is None:
            return limit

        return max(0, limit - int(current))
    except Exception:
        return DAILY_LIMITS.get(tool_name, 0)
