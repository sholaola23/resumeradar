"""Pick the frozen input set for the AI-features eval. No network, no keys.

Run: python eval/ai/build_cases.py SOURCE_DIR [--out eval/ai/cases.jsonl]

SOURCE_DIR holds the 7 Dec synthetic sets made by eval/generate_pairs.py:
pairs.jsonl and pairs.fresh2.jsonl (a held-out set of
new ads). Every CV and job ad in them is invented.

The eval set is 40 pairs:
- train (24): from pairs.jsonl (its dev and test splits belong to the keyword
  scoring eval and mean nothing here). Hillclimb tunes on these.
- heldout (16): from pairs.fresh2.jsonl, whose job ads never appear in train.
  Read only to confirm a change; never tune on them.

Within each split the pairs are spread across the variants (strong_literal,
strong_reworded, partial, career_changer, mismatch) and across tech, non-tech
and mixed roles, with no job ad used twice. No role appears in both splits. The choice is deterministic (sorted
by a hash of the id), so re-running gives the same file.
"""
import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

# variant -> count per split. Partial and career_changer get the most: they
# are where the model is most tempted to invent experience.
PLAN = {
    # mismatch first: there are few of them, so they get first pick of ads
    "train": {"mismatch": 3, "strong_literal": 5, "strong_reworded": 4, "partial": 6, "career_changer": 6},
    "heldout": {"mismatch": 2, "strong_literal": 3, "strong_reworded": 3, "partial": 4, "career_changer": 4},
}
KIND_ORDER = ["tech", "nontech", "mixed"]


def load(path):
    return [json.loads(line) for line in open(path) if line.strip()]


def order(row):
    return hashlib.sha256(row["id"].encode()).hexdigest()


def roles_of(row):
    """The ad's role, plus the CV's role for a mismatch pair."""
    if row["variant"] == "mismatch":
        return {row["family"], row["id"].split("--")[1]}
    return {row["family"]}


def pick(rows, plan):
    used_families, chosen = set(), []
    for variant, count in plan.items():
        pool = sorted((r for r in rows if r["variant"] == variant), key=order)
        taken = []
        # round-robin over kinds so each variant mixes tech, non-tech and mixed
        # (mismatch rows carry kind "mismatch"; their CV kind is in the id)
        kinds = KIND_ORDER if variant != "mismatch" else ["mismatch"]
        while len(taken) < count:
            progress = False
            for kind in kinds:
                if len(taken) >= count:
                    break
                for row in pool:
                    if row["kind"] == kind and row["family"] not in used_families and row not in taken:
                        taken.append(row)
                        used_families.add(row["family"])
                        progress = True
                        break
            if not progress:
                raise SystemExit(f"not enough distinct ads for {variant}")
        chosen += taken
    return chosen


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source_dir")
    parser.add_argument("--out", default=str(HERE / "cases.jsonl"))
    args = parser.parse_args()
    src = Path(args.source_dir)
    base = [r for r in load(src / "pairs.jsonl") if r["split"] != "disputed"]
    fresh2 = load(src / "pairs.fresh2.jsonl")
    # fresh2 covers half the 50 roles. Train only uses pairs whose roles
    # (ad and CV) are in the other half, so heldout tests roles the tuning
    # never saw.
    heldout_roles = {role for r in fresh2 for role in roles_of(r)}
    base = [r for r in base if not roles_of(r) & heldout_roles]
    cases = []
    for split, rows, source in (("train", base, "pairs.jsonl"), ("heldout", fresh2, "pairs.fresh2.jsonl")):
        for row in pick(rows, PLAN[split]):
            cases.append({
                "id": f"{split}--{row['id']}", "split": split, "variant": row["variant"], "kind": row["kind"],
                "job_title": row["job_title"], "job_text": row["job_text"], "cv_text": row["cv_text"],
                "source": source,
            })
    with open(args.out, "w") as handle:
        for case in cases:
            handle.write(json.dumps(case, ensure_ascii=False) + "\n")
    write_review(cases, Path(args.out).with_suffix(".md"))
    print(f"{len(cases)} cases written to {args.out}")


def fence(text):
    longest = max((len(run) for run in text.split("\n") if set(run) == {"`"}), default=0)
    return "`" * max(4, longest + 1)


def write_review(cases, path):
    lines = ["# AI-features eval: input set", "",
             "40 invented CV and job-ad pairs from the 7 Dec synthetic set. `train` comes from the dev split; "
             "`heldout` comes from fresh2 (new ads for a different half of the roles, never tuned on).", "",
             "| # | id | split | variant | kind | job title |", "|---|---|---|---|---|---|"]
    for i, c in enumerate(cases, 1):
        lines.append(f"| {i} | {c['id']} | {c['split']} | {c['variant']} | {c['kind']} | {c['job_title']} |")
    for i, c in enumerate(cases, 1):
        lines += ["", f"## {i}. {c['id']} ({c['split']}, {c['variant']})", "", "### Job ad", "",
                  fence(c["job_text"]), c["job_text"], fence(c["job_text"]), "", "### CV", "",
                  fence(c["cv_text"]), c["cv_text"], fence(c["cv_text"])]
    path.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
