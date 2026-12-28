# v4: no lengths of time the CV doesn't state in words

Target: years_ok (v3 train 86% at 4 reps; 13 of 96 rows fail). Guardrails: truthful, format_ok, relevant, specific, opening.
Failing sentences fall in two groups: durations worked out from dates ("six years as a groundworker", "nine years as a
teacher", certificates "in the last two years"), and the job ad's years requirement quoted while admitting a gap ("18
months rather than the 3+ years you ask"), which v2's "say plainly it isn't done yet" invited. Both break the existing
rule, which the model reads as "no years-of-experience headline". Change: rewrite the rule to cover any length of time,
single jobs and certificates, and gap admissions, with the wording to use instead. Ceiling about +0.13, near the noise
floor, so scored at 4 reps against v3 at 4 reps.
Note for Shola: quoting the ad's figure in an honest gap admission fails years_ok by design (the app rule bans echoing it).
