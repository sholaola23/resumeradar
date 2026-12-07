"""Build the frozen eval set from the two labelling passes. No network, no keys.

Run: .venv/bin/python eval/build_set.py RAW CHECK [--out eval/pairs.jsonl]

RAW is pairs.raw.jsonl (the writer's labels), CHECK is pairs.check.jsonl (a
second, independent labelling of the same pair). For each pair:

- If the two bands overlap and together span at most MAX_WIDTH points, the
  final band is their union. Otherwise the pair is "disputed": it is kept in
  the file for hand review but left out of the gate (split "disputed").
- decline_ok holds only when both passes say so.

Families are split into dev and test by alternating within each kind, so dev
and test each get a fair share of tech, non-tech and mixed roles, and no job
ad appears in both. Tune on dev only; the gate is read on test and all.

MISMATCHED cross-family pairs are added: a strong CV for one role against an
ad from a different kind of role. Their band is 0 to 20 and declining is fine.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

MAX_WIDTH = 30
MISMATCHED = 30


def load(path):
    return [json.loads(line) for line in open(path) if line.strip()]


def merge(raw, check):
    if check is None:
        return None
    low = min(raw["expected_low"], check["expected_low"])
    high = max(raw["expected_high"], check["expected_high"])
    overlap = (max(raw["expected_low"], check["expected_low"])
               <= min(raw["expected_high"], check["expected_high"]))
    if not overlap or high - low > MAX_WIDTH:
        return None
    return low, high


def splits(rows):
    by_kind = defaultdict(set)
    for row in rows:
        by_kind[row["kind"]].add(row["family"])
    out = {}
    for kind, families in by_kind.items():
        for i, family in enumerate(sorted(families)):
            out[family] = "dev" if i % 2 == 0 else "test"
    return out


def mismatched(rows, split_of):
    strong = sorted((r for r in rows if r["variant"] == "strong_literal"), key=lambda r: r["family"])
    jobs = {r["family"]: r for r in strong}
    families = sorted(jobs)
    out = []
    for i, cv_row in enumerate(strong):
        if len(out) >= MISMATCHED:
            break
        # walk forward to the first ad of another kind, deterministically
        for step in range(1, len(families)):
            other = jobs[families[(i * 7 + step) % len(families)]]
            if other["kind"] != cv_row["kind"]:
                break
        else:
            continue
        out.append({
            "id": f"mismatch--{cv_row['family']}--vs--{other['family']}",
            "family": other["family"], "kind": "mismatch", "variant": "mismatch",
            "split": split_of[other["family"]],
            "job_title": other["job_title"], "job_text": other["job_text"], "cv_text": cv_row["cv_text"],
            "expected_low": 0, "expected_high": 20, "decline_ok": True, "label": "rule: different kind of role",
        })
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("raw")
    parser.add_argument("check")
    parser.add_argument("--out", default=str(Path(__file__).with_name("pairs.jsonl")))
    parser.add_argument("--all-split", help="put every family in this split (e.g. fresh for a held-out set)")
    args = parser.parse_args()
    raw = load(args.raw)
    checks = {row["id"]: row for row in load(args.check)}
    split_of = splits(raw)
    if args.all_split:
        split_of = {family: args.all_split for family in split_of}
    out, disputed = [], 0
    for row in raw:
        check = checks.get(row["id"])
        band = merge(row, check)
        item = {key: row[key] for key in ("id", "family", "kind", "variant", "job_title", "job_text", "cv_text")}
        if band is None:
            disputed += 1
            item.update(split="disputed", expected_low=row["expected_low"], expected_high=row["expected_high"],
                        decline_ok=row["decline_ok"],
                        check_band=[check["expected_low"], check["expected_high"]] if check else None)
        else:
            item.update(split=split_of[row["family"]], expected_low=band[0], expected_high=band[1],
                        decline_ok=bool(row["decline_ok"] and check["decline_ok"]))
        out.append(item)
    out += mismatched(raw, split_of)
    out.sort(key=lambda r: r["id"])
    with open(args.out, "w") as handle:
        for item in out:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    counts = defaultdict(int)
    for item in out:
        counts[item["split"]] += 1
    print(f"{len(out)} pairs written to {args.out}: {dict(sorted(counts.items()))}; disputed {disputed}")


if __name__ == "__main__":
    main()
