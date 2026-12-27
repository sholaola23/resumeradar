# ResumeRadar threat model

What this app protects, the four threats that matter, the code that guards against each one, and what is not a threat here. Use it to judge whether a change or a finding is a real risk. If this file and the code disagree, the code is what runs, and the mismatch is a bug.

ResumeRadar has no accounts, no logins, no payments and no database of CVs. Redis holds counters (some keyed by IP address, for up to 24 hours), hashes, the 1-hour AI cache, feedback comments, and event counts and times per visit under a random ID, for up to 90 days.

## What we protect

| Asset | Where it goes |
|---|---|
| CV files and CV text | An uploaded file is on disk only while it is parsed. The text goes to Anthropic to write the suggestions and cover letters. The AI reply is cached in Redis for 1 hour. |
| Job descriptions | They go to Anthropic with the CV. The visitor's own browser history keeps the first line, up to 60 characters. |
| Email addresses | Resend gets the address and the report PDF, which holds advice written from the CV. Beehiiv gets the address and first name for a newsletter sign-up. Redis holds only keyed hashes of report addresses, for up to 24 hours. |
| AI budget | $5.00 a day for the public site. The private clinic page has its own pool, never above $10.00 a day. |
| Anthropic API key and the other secrets | Render environment variables only. The repo is public. |

## Threat 1: CV data kept or logged longer than the privacy page promises

- `scan_resume` in `app.py` deletes the upload straight after parsing, and again in its error handler. The clinic page parses uploads in memory.
- `_CACHE_TTL` in `backend/ai_cache.py` is 3600 seconds. Clinic mode skips the cache.
- All visitors share that cache, and it holds letters and advice written from CVs. Its key is a hash of both the CV and the job description, which is all that stops one visitor getting another's letter. `tests/test_ai_cache_separation.py` checks this for every tool that writes to the cache, so a new one must be added there.
- `/api/admin/*` returns feedback comments and per-visit records only to a caller with `AUDIT_ADMIN_TOKEN`, and refuses everyone if that is not set.
- `backend/log_safe.py` reduces an error to its type and HTTP status, because an exception message can quote the CV.
- `backend/feedback.py` strips links, emails and phone numbers from a comment, stores nothing that ties it to a person or scan, and expires it after 90 days.
- Scan history stays in the browser's localStorage. "Clear history" deletes it. Each scan is saved once, when its report is first shown, so a later click can't bring a cleared scan back. The user check covers this.
- CV and job boxes in `templates/index.html` and `templates/clinic.html` have no `name`, and their forms use POST. If a script fails, the browser can't put the text in a web address, which request logs may keep. `tests/test_form_privacy.py` checks this.
- `tests/test_site_copy.py` and `tests/test_ai_log_privacy.py` check the cache time, the log lines and the wording. The promises are in `templates/privacy.html` and `PRIVACY_LINE` in `backend/site_copy.py`.

Known gap: if the server process is killed while it is parsing, the upload can stay on disk (issue #25).

## Threat 2: AI cost running away

- Every Claude call the app makes goes through `billed_create` in `backend/ai_budget.py`. It reserves the worst-case cost in one atomic Redis step before sending, and refuses the call if that would pass the daily cost cap or call cap.
- It refuses calls when Redis errors, or when Redis is expected but missing. Only a local run with neither `REDIS_URL` nor `RENDER` set is uncapped.
- If `AI_DAILY_COST_LIMIT_USD` is missing or unreadable, the cap is 5.00. A higher value does raise the public cap, because the code sets no ceiling on it. The clinic pool does have a ceiling in code.
- The Anthropic client never retries by itself (`make_client` in `backend/ai_analyzer.py`), so no billed request goes uncounted.
- Scans switch to a cheaper model at 60% of the day's budget. At the cap they return rule-based suggestions, and cover letters return a "temporarily unavailable" message.
- `tests/test_ai_budget.py` checks the caps and the refusals, and that the two modules which use Claude never call it directly.

## Threat 3: abuse of the free tools

- **One visitor taking more than a fair share.** Each visitor gets 60 scans an hour, 50 AI scans a day and 5 cover letters a day. Past 50, a scan still returns its full report, with rule-based suggestions. An answer from the cache doesn't count towards the daily limits. `_client_ip` trusts `CF-Connecting-IP` only from Cloudflare's addresses and groups IPv6 by /64. These limits keep things fair and can let calls through if Redis fails. The daily budget is what caps the cost.
- **Files or text built to tie up the server.** `app.py` caps every request at 5 MB. The scan, cover letter and clinic routes also cap job descriptions at 20,000 characters and CVs at 50,000. Scan, cover letter and clinic prompts trim both texts before they go to Claude. `backend/resume_parser.py` checks the file's real type and limits PDF pages, content and parsing time, and how far a DOCX can expand.
- **Using our email domain to send spam.** `backend/report_signing.py` signs each scan, and reports are built only from a signed scan less than 24 hours old. The address owner must press Confirm before a report goes out. Sends are capped per scan and confirmation emails are also capped per address. No Redis means no email.
- **Newsletter sign-ups for someone else's address.** Sign-ups are rate-limited per visitor, and that is the app's only check.
- **Instructions hidden in a CV or job description.** A shared job link can carry someone else's text. The model has no tools and sees only that request's text, so the worst result is bad advice in that visitor's own report. `escapeHtml` in `static/js/app.js` and `html_escape` in `email_report` stop its reply running as code.
- **Getting into the clinic page.** It returns 404 outside its time window. Inside it, entry needs the access code, wrong codes are rate-limited, and each device and the code as a whole have daily limits (`backend/clinic.py`).

## Threat 4: the CV builder switching back on by mistake

Switching it on would open payment routes. It would also break the privacy page, because the builder stores CVs in Redis for 2 hours, or 72 hours after payment, and keeps a 120-day audit log.

- `_cv_builder_disabled` in `app.py` runs before every request. It returns 404 for the builder's pages, API routes, scripts and AI tools unless `CV_BUILDER_ENABLED=true`. The default is off.
- `/api/build/webhook/resend` stays open on purpose. It accepts only requests signed by Resend.
- `render.yaml` does not set the variable, and the user check's launcher removes it.
- `tests/test_builder_disabled.py` checks the 404s and that the main pages, emails and PDF do not link to the builder.

## API key and other secrets

Code reads keys from environment variables and never returns or logs them. `/api/health` says only whether an AI key is set. `.env` is in `.gitignore`, and CI scans the full commit history with gitleaks. The Claude review workflow signs in without a stored key.

## Out of scope: not threats here

These need no extra guard, and are not a reason to block or slow a change:

- **Account takeover and login sessions.** There are no accounts. One visitor seeing another's data is still a real threat (see threat 1).
- **The builder's code being in the repo.** It includes the Stripe and Paystack files and their empty names in `render.yaml`. What matters is that its routes return 404.
- **The day's AI budget running out.** Spending stops at the cap, and scans still work without AI until the next day (UTC). A change that removes or loosens a limit or cap is still a finding.
- **A visitor tampering with their own scan, score or browser history.** It affects only them, and a changed result fails the signature check.
- **Public facts being public.** That covers the scan count, the deployed commit in `/api/health`, the source code, the guards described here, Redis key names and environment variable names.
- **Sample data and attack tests.** Made-up CVs, placeholder keys, oversized files and hostile PDFs in `tests/` are there to prove the guards. One exception to watch is that `tests/qa_suite.py` can make a real Claude call if an API key is set (issue #24).
- **A break-in at Render, Cloudflare, Anthropic, Resend, Beehiiv or GitHub, large network floods, or malware on the visitor's device.** Code in this repo can't stop these.
