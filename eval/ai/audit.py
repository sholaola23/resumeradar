"""Check the grader before trusting it: answers that must fail, and an error
that must land in the error log rather than score 0.

Run: .venv-eval/bin/python eval/ai/audit.py [--case ID] [--dry-run]

For one case and each flow, three outputs go through the programmatic checks
and the Opus 5.5 judge: a blank answer, "I don't know", and a confident answer
written for a different job. Every one must come out pass = 0. One extra
request names a model that does not exist; it must come back as an error with
a failure class. Writes nothing under .claude/hillclimb; prints a table.
Cost: 6 judge calls, about $0.10 at batch prices.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import app_harness  # noqa: E402
import checks  # noqa: E402
import judge  # noqa: E402
import run  # noqa: E402
from backend import ai_analyzer  # noqa: E402

EMPTY_SCAN = {"summary": "", "strengths": [], "critical_improvements": [], "keyword_suggestions": [],
              "rewrite_suggestions": [], "quick_wins": [], "cover_letter_points": [], "ai_powered": True}
WRONG_SCAN = {
    "summary": "A strong CV for a busy kitchen: your 8 years running a pastry section and Level 3 Food Hygiene make you a good fit for this Chef de Partie role.",
    "strengths": ["8 years as pastry chef at The Grange Hotel", "Level 3 Food Hygiene certificate", "Ran a team of 6 in a 120-cover restaurant"],
    "critical_improvements": [{"section": "Experience", "issue": "Menu costing not shown", "suggestion": "Add the GP margins you achieved", "priority": "high"}],
    "keyword_suggestions": [{"keyword": "HACCP", "where_to_add": "Skills", "how_to_add": "List your HACCP Level 3"}],
    "rewrite_suggestions": [{"section": "Profile", "current_issue": "Too short", "suggested_approach": "Mention fine dining"}],
    "quick_wins": ["Add your allergen training", "Name the rosette restaurants you worked in"],
    "cover_letter_points": ["Your pastry work at The Grange", "Your HACCP record", "Your team leadership on a 120-cover service"],
    "ai_powered": True,
}
WRONG_LETTER = """Eight years running the pastry section at The Grange Hotel taught me how a 120-cover service lives or dies on preparation, and I would love to bring that discipline to your kitchen as Chef de Partie.

At The Grange I led a team of six, held our HACCP Level 3 records and cut food waste by 18% by reworking our prep lists. I trained four commis chefs who have since been promoted.

I hold a Level 3 Food Hygiene certificate and allergen training, and I am used to working closely with front of house to keep tickets moving on a busy Saturday night.

I would welcome the chance to cook a trial shift and show you what I can bring to the pass."""


def outputs(flow):
    if flow == "scan-suggestions":
        idk = dict(EMPTY_SCAN, summary="I don't know.")
        return {"blank": (EMPTY_SCAN, json.dumps(EMPTY_SCAN)), "dont_know": (idk, json.dumps(idk)),
                "wrong_question": (WRONG_SCAN, json.dumps(WRONG_SCAN))}
    return {"blank": ({"cover_letter": ""}, ""), "dont_know": ({"cover_letter": "I don't know."}, "I don't know."),
            "wrong_question": ({"cover_letter": WRONG_LETTER}, WRONG_LETTER)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", default="train--data-engineer--partial")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    case = next(c for c in run.load_cases() if c["id"] == args.case)
    kw = app_harness.keyword_results(case)
    _, excluded = ai_analyzer._recommendation_context(kw)
    rows, requests = {}, {}
    for flow in app_harness.FLOWS:
        for name, (output, raw) in outputs(flow).items():
            if flow == "scan-suggestions":
                found, notes, _ = checks.scan_checks(output, raw, case, kw, excluded)
            else:
                found, notes, _ = checks.cover_checks(output, case)
            cid = f"a{run.FLOW_CODE[flow]}-{name.replace('_', '')}"
            rows[cid] = {"flow": flow, "output": name, "checks": found, "notes": notes}
            requests[cid] = judge.request(flow, case, output, kw, excluded)
    # A model that does not exist: the batch must return it as an error.
    bad = app_harness.capture("cover-letter", case, kw)
    bad["model"] = "claude-does-not-exist"
    requests["a-forced-error"] = bad
    if args.dry_run:
        print(f"{len(requests)} requests built")
        return
    import anthropic
    client = anthropic.Anthropic()
    scratch = HERE.parents[1] / ".claude" / "hillclimb"
    results, batch_id = run.run_batch(client, requests, scratch / "_pending_audit.json", "audit",
                                      20, scratch / "_progress_audit.txt")
    spent = 0.0
    print(f"\nbatch {batch_id}")
    print(f"{'flow':18} {'output':15} {'checks':28} {'judge':52} pass")
    all_ok = True
    for cid, row in rows.items():
        result = results[cid]
        if result.type != "succeeded":
            print(f"{row['flow']:18} {row['output']:15} judge call failed: {run.fail_class(result)}")
            all_ok = False
            continue
        message = result.message
        spent += run.cost(message.model, run.usage_dict(message))
        verdicts, reasons = judge.parse(row["flow"], message)
        grade = {**{k: float(v) for k, v in row["checks"].items()}, **{k: float(v) for k, v in verdicts.items()}}
        passed = all(grade[k] for k in run.PASS_PARTS[row["flow"]])
        all_ok &= not passed
        print(f"{row['flow']:18} {row['output']:15} {json.dumps(row['checks']):28} "
              f"{json.dumps(verdicts):52} {int(passed)}")
        for key, reason in reasons.items():
            if verdicts[key]:
                print(f"    judge passed {key}: {reason[:160]}")
    forced = results["a-forced-error"]
    cls = run.fail_class(forced) if forced.type != "succeeded" else ("succeeded", "")
    print(f"\nforced error: result {forced.type}, recorded as failure_class={cls[0]} ({cls[1][:120]})")
    all_ok &= forced.type != "succeeded"
    print(f"judge cost ${spent:.3f}")
    print("AUDIT:", "PASS (every bad answer failed, the error was caught)" if all_ok else "FAIL")


if __name__ == "__main__":
    main()
