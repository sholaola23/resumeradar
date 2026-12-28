# v2: state experience only as the CV states it

Target: truthful (v1 train 58%). Guardrails: relevant 92%, specific 92%, opening 92%, format_ok 100%, years_ok 90%.

Analyzer (fresh subagent, v1 train traces only) found 20 of 48 rows failing truthful, 0 clear judge errors:
- A, 13 rows: a job-ad requirement written onto nearby CV experience ("it taught me...", "gave me exposure to...",
  "close to the core of what you need"). Caused by item 2 ("connect experience to requirements") plus v1's
  "link it honestly to the nearest thing the CV shows".
- B, 5 rows: separate CV facts joined into a new claim (cause, alongside, context).
- C, 4 rows: a length of time pinned to the wrong employer or role.
- D, 5 rows: small quantity upgrades ("all", "daily").
A alone is worth about +0.17-0.19, just under the noise floor; A, B and C share one cause (reframing CV facts),
so this round fixes them together: item 2 becomes requirement -> CV fact pairs; new rules ban job-ad terms
written as experience, "covers the role" claims, joined facts and misattributed durations; plus a final check
of job-ad terms. Risk: relevant on mismatch cases, which leaned on the banned bridges.
