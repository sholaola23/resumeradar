"""Score the synthetic eval set with ResumeRadar's keyword engine. No network, no keys.

Run: .venv/bin/python eval/run_eval.py [--pairs eval/pairs.jsonl] [--save results.json] [--compare base.json]

A pair passes when the engine's keyword match estimate lands inside the
labelled band (with TOLERANCE points either side), or when the engine declines
to score and the label says declining is reasonable. Accuracy is the share of
pairs that pass. --compare lists every pair that passed in the base run and
fails now (a regression); the release gate needs +10 points and none.
Shola agreed (7 Dec) that regressions in the strong_reworded group do not
block the gate: its labels assume the checker understands paraphrase, and
master and branch both fail most of it. They are still listed.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import keyword_engine as engine  # noqa: E402

TOLERANCE = 5
GATE_SKIPS_REGRESSIONS_IN = {"strong_reworded"}


def score_pair(pair):
    result = engine.calculate_match(engine.extract_keywords_from_text(pair["cv_text"]),
                                    engine.extract_keywords_from_text(pair["job_text"], strict=True))
    score = result["overall_score"]
    low, high = pair["expected_low"] - TOLERANCE, pair["expected_high"] + TOLERANCE
    if score is None:
        passed, error = bool(pair["decline_ok"]), 0 if pair["decline_ok"] else None
    else:
        passed = low <= score <= high
        error = 0 if passed else min(abs(score - low), abs(score - high))
    return {"id": pair["id"], "split": pair.get("split", "all"), "kind": pair.get("kind", ""),
            "variant": pair.get("variant", ""), "score": score, "band": [pair["expected_low"], pair["expected_high"]],
            "passed": passed, "error": error,
            "missing": sorted(term for category, terms in result["missing_keywords"].items()
                              if category != "action_verbs" for term in terms)}


def summarise(rows):
    groups = defaultdict(list)
    for row in rows:
        for key in ("all", f"split:{row['split']}", f"kind:{row['kind']}", f"variant:{row['variant']}"):
            groups[key].append(row)
    return {key: {"pairs": len(items), "passed": sum(r["passed"] for r in items),
                  "accuracy": round(100 * sum(r["passed"] for r in items) / len(items), 1)}
            for key, items in sorted(groups.items())}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pairs", default=str(ROOT / "eval" / "pairs.jsonl"))
    parser.add_argument("--save")
    parser.add_argument("--compare")
    parser.add_argument("--show-fails", action="store_true")
    parser.add_argument("--split", help="score only this split (dev or test); disputed pairs are always left out")
    args = parser.parse_args()
    pairs = [json.loads(line) for line in open(args.pairs) if line.strip()]
    pairs = [p for p in pairs if p.get("split") != "disputed" and (not args.split or p.get("split") == args.split)]
    rows = [score_pair(pair) for pair in pairs]
    summary = summarise(rows)
    for key, item in summary.items():
        print(f"{key:28} {item['passed']:4}/{item['pairs']:<4} {item['accuracy']:5.1f}%")
    if args.show_fails:
        for row in rows:
            if not row["passed"]:
                print(f"FAIL {row['id']:45} score={row['score']} band={row['band']} missing={row['missing'][:8]}")
    if args.save:
        Path(args.save).write_text(json.dumps({"summary": summary, "rows": rows}, indent=1))
    if args.compare:
        scored = {row["id"] for row in rows}
        base = {row["id"]: row for row in json.loads(Path(args.compare).read_text())["rows"] if row["id"] in scored}
        regressions = [row for row in rows if base.get(row["id"], {}).get("passed") and not row["passed"]]
        base_acc = round(100 * sum(r["passed"] for r in base.values()) / len(base), 1)
        gain = round(summary["all"]["accuracy"] - base_acc, 1)
        print(f"\nbase {base_acc}% -> now {summary['all']['accuracy']}% ({gain:+} points); regressions: {len(regressions)}")
        for row in regressions:
            print(f"REGRESSION {row['id']} score={row['score']} band={row['band']}")
        blocking = [row for row in regressions if row["variant"] not in GATE_SKIPS_REGRESSIONS_IN]
        print(f"regressions that block the gate: {len(blocking)}")
        gate = gain >= 10 and not blocking
        print("GATE:", "PASS" if gate else "FAIL")
        sys.exit(0 if gate else 1)


if __name__ == "__main__":
    main()
