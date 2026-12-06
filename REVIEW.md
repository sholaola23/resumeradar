# What a ResumeRadar review must check

Every review of a change here checks the three rules below, whichever route runs it. The full checklist, with a trigger, a check and a source for each item, is `.claude/skills/resumeradar-final-review/SKILL.md`. The Claude review workflow reads that checklist from `master`.

## 1. The score is a keyword match estimate

- The score is a keyword match estimate against the job description. Page text, emails, the PDF, `static/llms.txt`, role pages and AI prompts never call it an employer's ATS score, an ATS pass mark or a hiring prediction.
- Nothing promises interviews or jobs.
- AI prompts still tell the model not to invent experience, metrics or skills.
- A change to how `backend/keyword_engine.py` scores must say why in the PR and update `tests/test_keyword_quality.py` to show the new score on a sample CV.
- Checklist items: S1 and W2.

## 2. AI spend stays capped

- Every Claude call goes through `backend/ai_budget.py`, which caps daily cost and calls and fails closed when Redis errors.
- Every AI route has a Flask-Limiter limit. The free tools also call the per-visitor daily limits in `backend/ai_ratelimit.py`. Both are keyed on `_client_ip()`, never `request.remote_addr`.
- `AI_DAILY_COST_LIMIT_USD` is 5.00 on Render. A change must not raise it, raise the code's fallback of 50.00 or the other caps, or add a call that skips the budget or the limits.
- A model change in `backend/ai_analyzer.py` says what it costs, and a new model gets its price in `_PRICING` in `backend/ai_budget.py`.
- Checklist item: A1.

## 3. The CV builder stays off

- With `CV_BUILDER_ENABLED` unset, `/build`, every `/api/build/*` route and the builder's JS and CSS return 404. Only `/api/build/webhook/resend` stays open.
- Nothing outside the test process sets `CV_BUILDER_ENABLED`, and no Stripe or Paystack key or price is added, in code, `render.yaml`, `.env.example` or CI.
- No link, button or redirect to `/build` is reachable from any page, email, the PDF, the sitemap or `llms.txt`.
- `tests/test_builder_disabled.py` still checks all of this.
- Checklist item: M1.

## Not a finding

- Style, naming or tidying, and older wording the change didn't touch.
- "resume" where it is part of an existing page URL, title or the product name.
- The builder's code still being in the repo (`backend/cv_builder.py`, `cv_*_generator.py`, `bundle_credits.py`, `stripe_utils.py`, `paystack_utils.py`, and the old Stripe and Paystack names in `render.yaml`). It stays switched off, not deleted.
- The 429 "Daily limit reached" message and the "temporarily unavailable due to high demand" message. These are the limits working.
- A finding the reviewer can't back with a file and line, a failing input or the exact test that would prove it.
