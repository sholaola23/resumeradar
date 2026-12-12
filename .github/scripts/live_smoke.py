"""Live smoke check, run after every push to master (live-smoke.yml).

Waits until the site reports the expected commit in /api/health, then checks
the release with read-only requests:
- /api/health is healthy and AI is on
- the home, privacy and share pages, app.js and style.css return 200
- /build, /api/build/create-checkout and builder.js return 404 (builder off)
- /api/scan answers a too-short job description with its 400 message, which
  proves the scan route is up while spending no AI credit and adding nothing
  to the public scan count (both happen only after a scan passes validation)

It sends no CV text and no email. Standard library only.

Usage: python live_smoke.py BASE_URL [EXPECTED_COMMIT]
With no EXPECTED_COMMIT it skips the wait (for a manual run).
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

WAIT_SECONDS = int(os.getenv("SMOKE_WAIT_SECONDS", "1200"))
POLL_SECONDS = int(os.getenv("SMOKE_POLL_SECONDS", "20"))
USER_AGENT = "resumeradar-live-smoke"

# Fails the scan route's "too short" check, which runs before any AI call or
# scan count. tests/test_live_smoke.py posts this same form to prove that.
PROBE_SCAN = {
    "job_description": "Smoke check, not a real job.",
    "resume_text": "Smoke check.",
}


def fetch(base, path, data=None):
    """Return (status, body text). Never raises on an HTTP error status."""
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(base + path, data=body,
                                 headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8", "replace")
    except OSError as err:  # DNS, TLS, timeout, refused connection
        return None, f"no response: {err}"


def health(base):
    status, text = fetch(base, "/api/health")
    try:
        return status, json.loads(text)
    except ValueError:
        return status, {}


def wait_for_commit(base, expected):
    deadline = time.monotonic() + WAIT_SECONDS
    seen = None
    while time.monotonic() < deadline:
        _, data = health(base)
        seen = data.get("commit")
        if seen == expected:
            print(f"Live site is on {expected}")
            return True
        time.sleep(POLL_SECONDS)
    print(f"FAIL: after {WAIT_SECONDS}s the live site still reports commit "
          f"{seen!r}, not {expected}. The Render deploy failed or is stuck.")
    return False


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    base = sys.argv[1].rstrip("/")
    expected = sys.argv[2] if len(sys.argv) > 2 else ""

    if expected and not wait_for_commit(base, expected):
        return 1

    failures = []

    def check(name, ok, detail=""):
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" ({detail})"))
        if not ok:
            failures.append(name)

    status, data = health(base)
    check("/api/health returns 200", status == 200, status)
    check("/api/health says healthy", data.get("status") == "healthy", data)
    check("/api/health says AI is on", data.get("ai_enabled") is True,
          "ANTHROPIC_API_KEY missing on Render")

    for path in ("/", "/privacy", "/share", "/static/js/app.js", "/static/css/style.css"):
        status, _ = fetch(base, path)
        check(f"{path} returns 200", status == 200, status)

    for path in ("/build", "/api/build/create-checkout", "/static/js/builder.js"):
        status, _ = fetch(base, path)
        check(f"{path} returns 404 (builder off)", status == 404, status)

    status, text = fetch(base, "/api/scan", PROBE_SCAN)
    check("/api/scan rejects a too-short job description with 400",
          status == 400 and "too short" in text, f"{status} {text[:120]}")

    print("STATUS: " + ("ALL CLEAR" if not failures else f"{len(failures)} FAILED"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
