# v3: give the length rule a margin

Target: format_ok (v2 train 94%; 3 of 48 letters over 350 words, 11 over 330, max 381). Guardrails: truthful 81%, relevant, specific, opening, years_ok.
"Keep it under 350 words" puts the target at the limit, and the model overshoots it. Change: aim for 230-300 words, keep
350 as the hard limit, and cut a point rather than compress. Ceiling about +0.06 on format_ok, inside the noise floor;
run because Shola asked for length second. Mechanism check: word-count max and count over 330 should fall.
