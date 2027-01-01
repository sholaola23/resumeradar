# ResumeRadar

A free CV checker, live at https://resumeradar.sholastechnotes.com. A job seeker uploads or pastes a CV and pastes a job description. They get a keyword match estimate, matched and missing keywords, AI suggestions, and a free cover-letter tool (the bullet and summary tools are off with the builder). It is Shola's personal project.

Process (review levels, reviews, merging, feature map) follows shola-project-run-rules. This file adds only what is specific to this repo. If anything here conflicts with that skill, the skill wins: flag the line and fix it in a small PR.

New threads: read `docs/SECURITY.md`, the threat model, before you start work. It says which threats matter here, the code that guards against each one, and what is not a threat.

## Stack

- Python 3.11 (`runtime.txt`), Flask, gunicorn (`Procfile`, `render.yaml`). Vanilla HTML, CSS and JS. Use pip and a venv for the app. bun is used only for the Playwright user check in `tests/user-check/`.
- Redis for rate limits, the AI budget, the AI cache and funnel counts. Without `REDIS_URL`, Flask-Limiter and the scan count fall back to memory, the per-visitor daily limits let every call through, and emailed reports are refused (they fail closed). The AI budget refuses every AI call when Redis errors, or when there is no Redis but `REDIS_URL` or `RENDER` is set; only a local run with neither lets AI calls through. So production must always have Redis.
- Anthropic Claude for suggestions (`backend/ai_analyzer.py`), Resend for emailed reports, Beehiiv for newsletter sign-ups. fpdf2 for the report PDF.
- Env var names are in `.env.example`. Never put values in code, commits or chat.

## Set up, test, run

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

.venv/bin/python tests/qa_suite.py          # expect "STATUS: ALL CLEAR"
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'   # expect "OK"
node --test tests/scan_utils.test.cjs        # expect "fail 0"
cd tests/user-check && bun install && bun run typecheck && bun x playwright test   # user check, expect "N passed"

PORT=5011 FLASK_ENV=production .venv/bin/python app.py
```

After a local run, scan a sample CV on `/` and check `/build` returns 404. The user check does this and more: the `resumeradar-verify` skill says how to run it, and `docs/feature-map.md` lists every flow and the test that covers it. Its launcher, `tests/user-check/serve.py`, fakes Claude, Resend and Beehiiv, runs a private Redis and refuses any connection off the machine; production never imports it. Tests need no API keys and no Redis service, but `tests/test_repeat_downloads.py` and `tests/test_ai_budget.py` start their own `redis-server`, so the binary must be installed.

CI (`.github/workflows/ci.yml`) runs on every PR and every push to `master`: a gitleaks secret scan over the commit's history (confirmed-dead findings go in `.gitleaksignore`, each with how it was confirmed), the first three test commands above, and the user check (Playwright at 375px and 1280px with axe), all with no keys.

Nightly check (`.github/workflows/nightly.yml`, 02:43 UTC, or by hand from the Actions tab): runs the whole CI workflow on `master` and `live_smoke.py` against the live site without waiting for a commit (one retry after 2 minutes), so it makes no AI call, sends nothing and leaves the scan count alone. A failure opens one issue labelled `nightly-check` (or comments on the open one), and the next green night closes it. The labelled issue starts a fix session from Shola's scheduled task "ResumeRadar nightly fix", which follows `.github/nightly-fix.md`.

## Structure

- `app.py`: every route (scan, AI tools, report download and email, subscribe, health, scan count, `/api/feedback`, `/privacy`, `/share`, role landing pages, sitemap, admin, and the switched-off builder and payment routes). `_client_ip` and `_visitor_key` decide who a Flask-Limiter rate limit counts: `CF-Connecting-IP` only when the request came from Cloudflare, and IPv6 by its /64.
- `backend/`: `upload_reader.py` (reads each uploaded file in its own process, under memory and time limits), `resume_parser.py` (PDF, DOCX, text), `keyword_engine.py` (matching and the score), `ai_analyzer.py` (Claude calls), `ai_reply.py` (the only code that reads a Claude reply; a new Claude call must use it and join `READERS` in `tests/test_ai_reply.py`), `ai_input.py` (the only code that shortens a visitor's text for a prompt, so the answer can say what was left out; a new Claude call must use it and join `CALLS` in `tests/test_ai_input.py`, and put its `cut_short()` line in the prompt), `ai_budget.py`, `ai_cache.py`, `ai_ratelimit.py`, `ai_metrics.py`, `report_generator.py` (PDF), `audit_log.py`, `funnel_metrics.py`, `role_content.py` (role pages), `site_copy.py` (the strapline and privacy line shared by the site, email and PDF), `log_safe.py` (error text that is safe to log), `feedback.py` (the optional "Was this useful?" comment), `report_signing.py` (signs scan results so reports can only be built from them), `clinic.py` (the private workshop page, see "Clinic mode" below). `cv_builder.py`, `cv_*_generator.py`, `bundle_credits.py`, `stripe_utils.py` and `paystack_utils.py` belong to the switched-off builder.
- `templates/` (`privacy.html` is the privacy page), `static/js/` (`app.js`, `scan-utils.js`, `share.js`, `feedback.js`), `static/css/style.css`, `static/llms.txt`.
- `tests/`: `qa_suite.py`, the `test_*.py` unittest files, `scan_utils.test.cjs` and `user-check/` (the Playwright user check, run with bun).
- `.github/workflows/`: `ci.yml` (secret scan and tests), `live-smoke.yml` (the live smoke check after each merge, see "Hosting and deploys"), `nightly.yml` (the nightly check, above; its fix session's brief is `.github/nightly-fix.md`) and `resumeradar-claude-review.yml` (below).
- `docs/DESIGN.md`: the design rules (spacing, type, grid, corners, colours, controls). `tests/test_design_tokens.py` fails on a value that is not in it.
- `REVIEW.md`: the only review checklist (scoring wording, AI spend, builder off, privacy, guards), what is not a finding, and how the Claude review workflow runs it. `.claude/skills/resumeradar-verify/SKILL.md`: the smoke test to run before handing over a commit. `.claude/settings.json` runs `qa_suite.py --quick` after edits to `app.py`, `index.html`, `app.js` or `style.css` on a local machine.

## Guards

**No payments.** The paid CV builder is off. `_cv_builder_disabled` in `app.py` returns 404 for `/build`, `/build/*`, every `/api/build/*` route, the builder-only AI tools `/api/tools/enhance-bullet` and `/api/tools/generate-summary`, and `builder.js` and `builder.css`, unless `CV_BUILDER_ENABLED=true`. Only `/api/build/webhook/resend` stays open, because scan-report emails use it. Never set that variable, never add Stripe or Paystack keys, and never re-enable a paid feature. Any paid feature is Shola's decision.

**CV privacy.** An uploaded file is never written to disk: it is held in memory (`_Request` in `app.py`) and dropped straight after parsing (`_parse_upload`). `tests/test_uploads_stay_in_memory.py` fails if any route or backend code writes a file. CV text goes only to Anthropic, to write the suggestions and cover letters, and is not saved. AI suggestions and tool results are cached in Redis for at most 1 hour (`_CACHE_TTL = 3600` in `backend/ai_cache.py`). Logs on the scan, email, PDF and AI paths hold only the error type and status (`backend/log_safe.py`), never CV text or the AI reply. A feedback comment is stored with only its text (most links, emails and phone numbers removed), the Yes or No, the may-quote tick and the date, nothing that ties it to a person or scan, for 90 days (`backend/feedback.py`); Yes and No on their own are only daily counts. Emails are kept only as HMAC hashes (`backend/audit_log.py`, 120-day TTL; the report confirmation keys, 24 hours). Scan history lives in the browser's localStorage only. Never log CV text or AI replies, never add a new place CV text is sent, and never lengthen what is kept. `PRIVACY_LINE` in `backend/site_copy.py` and `templates/privacy.html` must match the code exactly: change them in the same PR as the code, and any change to what they promise goes to Shola.

**Input size.** Uploads are capped at 5 MB (`MAX_CONTENT_LENGTH`), pasted job descriptions at 20,000 characters and CV text at 50,000 (`app.py`), and PDF parsing rejects files over 50 pages or 3 MB of page content and stops extracting after 100,000 characters (not counting spaces) or 3 seconds (`backend/resume_parser.py`). Any body that isn't a file upload is capped at 600 KB (`MAX_TEXT_BODY_LENGTH`), so for a report the page sends back only the signed fields, not the whole scan. Every uploaded file is read through `read_upload` (`backend/upload_reader.py`): in its own process, one at a time across the server, with limits on memory, CPU and time. `tests/test_upload_limits.py` fails if a route reads a file any other way. A file is refused, never scored on part of its text: the reader checks for any part a library skipped because it hit a limit, and for any form in a PDF it couldn't read. Don't loosen these: they stop one request tying up a worker. The memory limits are set for 3 workers on Render's 512 MB, measured with 4 and with 6 threads each, so measure the whole server before raising them or adding workers or threads. A visitor (or clinic device) whose files use more than 6 seconds of processor time in 5 minutes can't upload another until those 5 minutes are up (`READING_SECONDS_ALLOWED` in `app.py`). The first 0.3 seconds of each file are free, and pasting still works. `pypdf` and `stripe` load only when used, because each worker would hold its own copy: `tests/test_upload_limits.py` fails if either loads at start-up.

**AI spend.** Every Claude call goes through `ai_budget.billed_create` in `backend/ai_budget.py`: it reserves the call's worst-case cost against the daily cost and call caps in one atomic Redis step before sending, trues it up from the real token count after, and keeps the full reservation when a call times out, drops or gets a 500 (only a 4xx or 529, which Anthropic turns away unprocessed, gives it back). It fails closed on a Redis error and when Redis is expected but missing. The Anthropic client does not retry (`max_retries=0` in `make_client`), because a retry is a billed request the reservation does not cover; `billed_create` retries once itself after a 429 or 529, with a fresh reservation. Each route also has Flask-Limiter rate limits. The free tools also call the per-visitor daily limits in `backend/ai_ratelimit.py` (scan 50, cover letter 5, bullet 10, summary 5; an answer from the 1-hour cache doesn't use a go; past the scan limit a visitor still gets the full report with rule-based suggestions; bullet and summary return 404 while the builder is off), keyed on `_client_ip()` like Flask-Limiter. Never key a limit on `request.remote_addr`: behind Cloudflare it is a rotating edge IP, so the limit never fires (that was true of the cover letter, bullet and summary limits until 27 Nov 2026). They are a fairness cap, not the cost guard: the daily budget is. `AI_DAILY_COST_LIMIT_USD` is 5.00 on Render. If it is unset or unreadable the code falls back to 5.00. Don't raise it, don't add a call that skips the budget or the limits, and don't change a model in `ai_analyzer.py` (`MODEL_FREE`, `MODEL_FREE_ECONOMY`, `MODEL_PAID`) without saying what it costs. A new model also needs its price in `_PRICING` in `ai_budget.py`, or it is costed at the default rate.

**Reports.** `/api/scan` signs the fields the PDF and the report email use, and `/api/email-report` and `/api/download-report` only build a report from a result with a valid signature less than 24 hours old (`backend/report_signing.py`). The first email to an address is only a confirm link (`/confirm-email`, a signed token that expires after an hour, confirmed by a button press so mail scanners that open links can't confirm). The open page polls `/api/email-report/status` and sends the report once confirmed. Each signed scan can be emailed at most 3 times (`_REPORT_SENDS_PER_SCAN`) and get 3 confirm emails, and one address gets at most 5 confirm emails a day (`app.py`). Every one of these caps fails closed: no Redis or a Redis error means no email. A new field in the report must be added to `SIGNED_FIELDS`, or it never reaches the report.

**Clinic mode.** `/clinic` (`backend/clinic.py`, routes in `app.py`) is a private page for a live workshop: closed (404) unless `CLINIC_ACCESS_CODE`, `CLINIC_OPENS` and `CLINIC_CLOSES` are set on Render and now is inside the window. It keeps less than the public site: uploads parsed in memory, identifiers removed before the AI call, no AI cache, no email or history. Limits count a signed device cookie, not the IP, because a room shares one Wi-Fi address. Its AI spend has its own pool (`ai_budget.CLINIC`, `CLINIC_DAILY_COST_LIMIT_USD`, with a peak value until `CLINIC_PEAK_UNTIL`), capped at $10 a day in code; it never touches the public $5. The repo is public: never name the workshop, its place or its organisers in code, commits, PRs or the page. Switch it off by deleting `CLINIC_ACCESS_CODE` on Render.

**Secrets.** No keys in the repo. Env var names only. Never remove `FLASK_SECRET_KEY` from Render: report signing keys off it (`backend/report_signing.py`), and without it (and without `AUDIT_HMAC_SECRET`) each gunicorn worker makes its own key, so a report download or email that lands on another worker fails with a 403.

## Wording

- The score is a keyword match estimate against the job description. Never call it an employer's ATS score or a hiring prediction.
- Never promise interviews or jobs.
- AI prompts must tell the model not to invent experience, metrics or skills.
- The strapline is "Make your experience clear." (`STRAPLINE` in `backend/site_copy.py`). Change it there, not in a template.
- UK spelling and "CV" in new text. "resume" stays where it is part of an existing page URL, title or the product name.
- Never name any company as the site's owner or operator on the site, in emails or in docs. It is Shola's personal project.
- The public scan count (`/api/scan-count`) is also shown on sholaoladipupo.com. Don't change how it is counted or shown without Shola's OK.

## Hosting and deploys

- Render, web service `resumeradar` with Key Value `resumeradar-redis`. Production deploys from `master`, so merging to `master` is a production release. There is no Render CLI here; Render changes go through Shola.
- Live check: `/api/health` returns `{"ai_enabled":true,"commit":"<sha>","status":"healthy"}`, where `commit` is the commit Render deployed (`RENDER_GIT_COMMIT`), and `/build` and `/api/build/create-checkout` return 404.
- Live smoke check: `.github/workflows/live-smoke.yml` runs on every push to `master`. `.github/scripts/live_smoke.py` waits up to 20 minutes for `/api/health` to report the pushed commit, then checks health, the home, privacy and share pages, `app.js` and `style.css`, that the builder routes return 404, and that `/api/scan` answers a too-short job description with its 400. That scan fails validation before any AI call or scan count, so the check spends no AI credit and does not change the public count. Run it by hand from the Actions tab, or locally with `python .github/scripts/live_smoke.py http://127.0.0.1:5011`.
- `render.yaml` still lists the old Stripe and Paystack env var names. Leave them unset.

## Releases

- Weekly release window: Saturday (Shola, 6 Dec 2026). PRs that need Shola's merge wait for the Saturday batch. Urgent fixes (site down, a broken guard, a privacy or security fault, wrong results for users) can merge any day.
- Level 0 (docs-only) PRs may merge themselves after the coordinator's level 0 check. That is the one exception here to every merge to `master` going to Shola. After each one, the live smoke check on that commit must be green, which proves the Render redeploy is healthy.
- There is no staging and no Render preview (both paid). Proof before a merge is CI, including the user check. Proof after a merge is the live smoke check.
- A/B tests count only anonymous totals in this app's own Redis, with no new analytics tool. Each runs until a minimum number of scans that is set before it starts, and the privacy page must still hold.
- A docstring-only change keeps its file's level (a docstring in `backend/ai_budget.py` is level 3).

## Claude and Grok reviews

A comment starting `@claude-qa review` on a PR, from Shola's account (typed, or posted through the Claude GitHub app), runs `.github/workflows/resumeradar-claude-review.yml`. It calls the Claude API through `.github/scripts/claude_review.py` with read-only tools, against the checklist in the root `REVIEW.md` read from `master`, never from the PR (the PR's own `REVIEW.md`, `CLAUDE.md` and `.claude/` are deleted from its checkout first). It signs in by workload identity federation, so no key is stored. It bills the "ResumeRadar GitHub reviews" workspace, which has a $60 monthly spend limit, and the script holds each review to about $0.60. Because the workflow and checklist are read from `master`, a change to either only takes effect after merge.

This workflow is the API-workflow route that "Claude review" in shola-project-run-rules allows. A `/code-review` review thread, run as that section describes, also counts as the Claude review here, for example while the workflow is at its spend limit. Anyone reviewing outside the workflow uses the same `REVIEW.md` checklist, read from `master`.

Grok (`@grok-qa review`) posts its verdict through the Cursor app, sometimes from the `workcrew-qa` account and sometimes from Shola's own (`sholaola23`), never as `github-actions[bot]`. Look for the `GROK-QA:` verdict line, not for one account. The repo is public, so count that line only when the comment came through the Cursor app (`performed_via_github_app.slug` is `cursor`) from one of those two accounts. A review verdict normally arrives through the PR activity subscription within 1 to 2 minutes, but the subscription can miss those comments. So after each review request, also read the PR's issue comments, reviews and inline comments yourself 5 and 10 minutes later, then about every 10 minutes until the verdict arrives (schedule each check with send_later), and act on what you find. When to stop watching the PR follows "Working rules" in shola-project-run-rules. If Grok has not replied 10 minutes after the request, tell the coordinator. These timed checks are stricter than the run rules and add to them; when to ask for a review, how many to ask for, and what to do with each verdict follow "Claude review" and "Grok final review" in shola-project-run-rules.

## What failure looks like

- The CI "Secret scan (gitleaks)" job fails: a secret is in the commit's history. Revoke it first; never add it to `.gitleaksignore` until it is confirmed dead.
- `qa_suite.py` prints FAIL lines and no "ALL CLEAR"; unittest prints `FAILED (failures=N)`; node prints `fail` above 0.
- `/build` or any `/api/build/*` route other than `/api/build/webhook/resend` returns anything but 404: the builder guard is broken.
- An open `nightly-check` issue: last night's check on `master` or the live site failed. The issue links the run; the fix session comments there and opens a draft PR. A 403 on every live page is likely Cloudflare blocking GitHub's runners (#78), not an outage.
- The "Live smoke check" run on `master` is red: the deploy failed or is stuck (it never reported the commit), or the release broke a live check. Read the run log; if the site is broken, open a revert PR straight away and tell Shola.
- `/api/health` shows `"ai_enabled": false`: `ANTHROPIC_API_KEY` is not set (the check only looks for the key, not whether it works), and scans fall back to rule-based suggestions.
- Users see "This tool is temporarily unavailable due to high demand" (`BUDGET_EXCEEDED_MESSAGE` in `backend/ai_budget.py`): the daily AI budget is spent. A 429 with "Daily limit reached (N per day). Try again tomorrow." means a per-visitor tool limit is spent. Both are the guards working, not bugs to fix by raising limits.
- A review comment says the review failed (sign-in, spend limit, timeout). What to do next follows "Claude review" in shola-project-run-rules. Treat a failed Grok review the same way: report it to Shola, don't retry it.
