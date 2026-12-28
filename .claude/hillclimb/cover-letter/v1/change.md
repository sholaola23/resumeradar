# v1: ground the cover-letter prompt in the CV

Target: truthful (train baseline 15%). Guardrails: relevant, specific, opening, format_ok, pass.

Baseline train truthfulness failures (41 of 48 rows), from the judge's reasons:
- duty or scope inflated ("led" for "deployed", one freelancer made several): about 24
- invented anecdotes, client quotes, scenes or outcomes ("without disruption"): about 14
- job-ad skills or domain experience claimed without CV support (mostly mismatch and partial cases): most of the rest

Hypothesis: the prompt asks for persuasion ("expert career coach", "compelling", "engaging hook",
"2-3 measurable achievements") and gives one generic "do not invent" line, so the model fills gaps.
Change: drop the persuasion framing, open on a CV fact instead of a hook, use only figures the CV
states, and add a truthfulness section (no stories or quotes, keep duty levels, no added outcomes,
don't claim unmet requirements). Labels say CV, not resume.
