"""Paired comparison of two variants of one flow, and hillclimb spend.

    .venv-eval/bin/python eval/ai/compare.py cover-letter baseline v1 --split train

Each case's score is its mean over reps. For each metric it prints both
means and the paired difference (B minus A) with a 95% t interval over the
cases both variants scored. A change "beats the noise" on a metric when the
interval's lower bound is above 0. Spend is summed from every variant's
results.jsonl plus billed failed attempts in errors.jsonl.
"""
import argparse
import json
import math
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import HILLCLIMB, cost  # noqa: E402

T95 = {5: 2.571, 10: 2.228, 15: 2.131, 16: 2.120, 20: 2.086, 23: 2.069, 30: 2.042, 39: 2.023}


def t95(df):
    return T95[min(T95, key=lambda k: abs(k - df))] if df < 40 else 1.96


def per_case(flow, variant, split):
    path = HILLCLIMB / flow / variant / "results.jsonl"
    out = {}
    for r in map(json.loads, path.open()):
        if split != "all" and r["split"] != split:
            continue
        for k, v in r["grade"].items():
            if isinstance(v, (int, float, bool)):
                out.setdefault(r["meta"]["case_id"], {}).setdefault(k, []).append(float(v))
    return {c: {k: st.mean(v) for k, v in m.items()} for c, m in out.items()}


def spend(flow, skip=("baseline",)):
    total = 0.0
    for vdir in sorted((HILLCLIMB / flow).iterdir()):
        if not vdir.is_dir() or vdir.name in skip or vdir.name.startswith("_"):
            continue
        if (vdir / "results.jsonl").exists():
            total += sum(json.loads(l)["cost_usd"] for l in (vdir / "results.jsonl").open())
        if (vdir / "errors.jsonl").exists():
            for e in map(json.loads, (vdir / "errors.jsonl").open()):
                if e.get("model"):
                    total += cost(e["model"], e.get("usage"))
                if e.get("judge_model"):
                    total += cost(e["judge_model"], e.get("judge_usage"))
    return total


def main():
    p = argparse.ArgumentParser()
    p.add_argument("flow")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--split", default="train", choices=["all", "train", "heldout"])
    args = p.parse_args()
    A, B = per_case(args.flow, args.a, args.split), per_case(args.flow, args.b, args.split)
    cases = sorted(set(A) & set(B))
    n = len(cases)
    print(f"{args.flow} {args.split}: {args.a} vs {args.b}, {n} paired cases")
    metrics = [m for m in A[cases[0]] if m in B[cases[0]]]
    for m in metrics:
        d = [B[c][m] - A[c][m] for c in cases]
        mean_d = st.mean(d)
        half = t95(n - 1) * (st.stdev(d) / math.sqrt(n)) if n > 1 else float("inf")
        ma, mb = st.mean(A[c][m] for c in cases), st.mean(B[c][m] for c in cases)
        verdict = "UP" if mean_d - half > 0 else ("DOWN" if mean_d + half < 0 else "noise")
        print(f"  {m:12s} {ma:6.3f} -> {mb:6.3f}  diff {mean_d:+.3f} +/-{half:.3f}  {verdict}")
    print(f"hillclimb spend so far (all variants except baseline): ${spend(args.flow):.3f}")


if __name__ == "__main__":
    main()
