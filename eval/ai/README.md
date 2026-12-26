# AI-features eval

Measures ResumeRadar's two Claude features: the scan suggestions (`get_ai_suggestions`) and the free cover letter (`generate_cover_letter`), both in `backend/ai_analyzer.py`. The keyword match estimate has its own eval (`eval/run_eval.py`).

## Inputs

`cases.jsonl`: 40 invented CV and job-ad pairs, picked by `build_cases.py` from the 7 Dec synthetic set (`eval/generate_pairs.py`). No real CV, applicant or employer.

- `train` (24): from `pairs.jsonl`. Tune on these.
- `heldout` (16): from `pairs.fresh2.jsonl`. Its roles never appear in train. Read only to confirm a change. It is `test_ids` in each flow's `_state.json`.

Each split mixes mismatch, strong_literal, strong_reworded, partial and career_changer CVs across tech, non-tech and mixed roles. `cases.md` shows every pair in full.

## How a case runs

`app_harness.py` calls the real entry point with `ai_budget.billed_create` stubbed, to capture the exact request the app builds. `run.py` sends those requests through the Message Batches API, then replays each reply through the same entry point, so the app's own parsing and clean-up produce what a user would see. No Redis, no live site, no Render.

## Grading

- Programmatic (`checks.py`): format (JSON parses without repair, all keys, item limits; letter under 350 words, 3+ paragraphs, no placeholders or salutation, first person, no stock opening), rules (cited match % equals the real score, excluded terms never suggested, "CV" not "resume", no ATS-score or interview promises), and no years-of-experience figure the CV does not state. `new_numbers` counts figures in neither the CV nor the ad; it is reported, not gated.
- Judge (`judge.py`): Claude Opus 5.5, structured output, pass or fail per rubric item. Scan: truthful, gaps_correct, grounded, actionable. Cover letter: truthful, relevant, specific, opening.
- `pass` (the headline): every gated check plus truthful (and gaps_correct for the scan).

## Run

```sh
python3.11 -m venv .venv-eval && .venv-eval/bin/pip install -r requirements.txt   # then: pip install -U anthropic
.venv-eval/bin/python eval/ai/run.py --approve-harness            # Shola only: records the harness hash, then exits
.venv-eval/bin/python eval/ai/run.py --flow both --reps 2         # full run, resumable
.venv-eval/bin/python eval/ai/run.py --summary                    # scores, sends nothing
```

Credentials come from `ant auth login` (workspace "ResumeRadar GitHub reviews"). Results go to `.claude/hillclimb/<flow>/<variant>/`.
