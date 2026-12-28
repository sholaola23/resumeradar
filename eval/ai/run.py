"""Eval runner for ResumeRadar's AI features: scan suggestions and cover letter.

Every CV and job ad is invented (eval/ai/cases.jsonl). Requests go through the
Message Batches API (half price); nothing touches the live site or Render.

Run from the repo root, in the eval venv (see eval/ai/README.md):
    .venv-eval/bin/python eval/ai/run.py --flow both --reps 2              # full baseline
    .venv-eval/bin/python eval/ai/run.py --flow both --limit 5 --reps 1    # pilot
    .venv-eval/bin/python eval/ai/run.py --dry-run ...                     # build requests, send nothing
    .venv-eval/bin/python eval/ai/run.py --summary                         # print scores, send nothing

Output, per flow, in .claude/hillclimb/<flow>/<variant>/:
    results.jsonl          one graded row per (case, rep)
    traces/<id>_rep<k>.json  the request, the raw reply and the app's output
    gen/<id>_rep<k>.json     the raw generation reply (lets the judge re-run alone)
    errors.jsonl           attempts that produced nothing gradeable, with a class
Resume is per (case, rep): a re-run only does what is missing, and re-attaches
to a batch that was still running when the runner stopped.

Harness gate: the runner hashes itself, app_harness.py, checks.py, judge.py
and cases.jsonl, and refuses to run when they changed since Shola last ran it
with --approve-harness (which only records the approval, then exits). That
flag is Shola's to pass, not an agent's.
"""
import argparse
import hashlib
import json
import math
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import app_harness  # noqa: E402
import checks  # noqa: E402
import judge  # noqa: E402
from backend import ai_analyzer  # noqa: E402

HILLCLIMB = ROOT / ".claude" / "hillclimb"
HARNESS_FILES = [HERE / "run.py", HERE / "app_harness.py", HERE / "checks.py", HERE / "judge.py",
                 HERE / "cases.jsonl"]
# Message Batches prices, $ per million tokens (half the list price). A model
# missing here stops the run: a stale or guessed rate would misreport cost.
BATCH_PRICES = {
    "claude-sonnet-5": (1.00, 5.00),
    "claude-opus-5-5": (2.00, 10.00),
    "claude-haiku-4-5-20251001": (0.50, 2.50),
    "claude-sonnet-5-5": (1.00, 5.00),
}
FLOW_CODE = {"scan-suggestions": "s", "cover-letter": "c"}
JUDGE_METRICS = {flow: list(r) for flow, r in judge.RUBRICS.items()}
CHECK_METRICS = {"scan-suggestions": ["format_ok", "rules_ok", "years_ok"],
                 "cover-letter": ["format_ok", "years_ok"]}
# pass = every check that guards a hard rule, plus the judge's truthfulness
# (and, for the scan, whether the gaps it names are real gaps)
PASS_PARTS = {"scan-suggestions": ["format_ok", "rules_ok", "years_ok", "truthful", "gaps_correct"],
              "cover-letter": ["format_ok", "years_ok", "truthful"]}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_cases():
    return [json.loads(line) for line in open(HERE / "cases.jsonl") if line.strip()]


def harness_sha(flow):
    digest = hashlib.sha256()
    state = HILLCLIMB / flow / "_state.json"
    extra = json.loads(state.read_text()).get("harness_paths", []) if state.exists() else []
    for path in HARNESS_FILES + [ROOT / p for p in extra]:
        digest.update(str(path.relative_to(ROOT)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def gate(flows, approve):
    for flow in flows:
        marker = HILLCLIMB / flow / "_harness_approved.sha"
        sha = harness_sha(flow)
        if approve:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(sha + "\n")
            print(f"{flow}: harness approved ({sha[:12]})")
        elif not marker.exists() or marker.read_text().strip() != sha:
            print(f"{flow}: the eval harness changed since it was last approved. Review the diff, "
                  "then run once with --approve-harness (Shola's call).", file=sys.stderr)
            sys.exit(2)


class Store:
    """Files for one (flow, variant)."""

    def __init__(self, flow, variant):
        self.flow, self.dir = flow, HILLCLIMB / flow / variant
        for sub in ("traces", "gen"):
            (self.dir / sub).mkdir(parents=True, exist_ok=True)

    def done(self):
        path = self.dir / "results.jsonl"
        if not path.exists():
            return set()
        return {(r["meta"]["case_id"], r["meta"]["rep"]) for r in map(json.loads, path.open()) if r}

    def gen_path(self, case_id, rep):
        return self.dir / "gen" / f"{case_id}_rep{rep}.json"

    def append(self, name, row):
        with (self.dir / name).open("a") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def cost(model, usage):
    if not usage:
        return 0.0
    if model not in BATCH_PRICES:
        raise SystemExit(f"no batch price for {model}: add it to BATCH_PRICES before running")
    p_in, p_out = BATCH_PRICES[model]
    return (usage.get("input_tokens", 0) * p_in + usage.get("output_tokens", 0) * p_out
            + usage.get("cache_creation_input_tokens", 0) * p_in * 1.25
            + usage.get("cache_read_input_tokens", 0) * p_in * 0.1) / 1e6


def usage_dict(message):
    u = message.usage
    return {k: getattr(u, k, 0) or 0 for k in
            ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}


def spent_and_rates(flows, variant):
    """Money already spent on this variant (graded rows, failed attempts and
    generations not yet graded), and the mean measured cost per generation
    and per judge call for each flow."""
    total, rates = 0.0, {}
    for flow in flows:
        vdir = HILLCLIMB / flow / variant
        rows = [json.loads(l) for l in (vdir / "results.jsonl").open()] if (vdir / "results.jsonl").exists() else []
        graded = {(r["meta"]["case_id"], r["meta"]["rep"]) for r in rows}
        total += sum(r["cost_usd"] for r in rows)
        if (vdir / "errors.jsonl").exists():
            for e in map(json.loads, (vdir / "errors.jsonl").open()):
                if e.get("model"):
                    total += cost(e["model"], e.get("usage"))
                if e.get("judge_model"):
                    total += cost(e["judge_model"], e.get("judge_usage"))
        gens = []
        for path in (vdir / "gen").glob("*.json") if (vdir / "gen").exists() else []:
            case_id, rep = path.stem.rsplit("_rep", 1)
            m = json.loads(path.read_text())["message"]
            c = cost(m["model"], m["usage"])
            gens.append(c)
            if (case_id, int(rep)) not in graded:
                total += c
        judged = [r["judge_cost_usd"] for r in rows if r.get("judge_model")]
        rates[flow] = (sum(gens) / len(gens) if gens else None, sum(judged) / len(judged) if judged else None)
    return total, rates


def check_budget(budget, flows, variant, n_gen, n_judge):
    """Stop before sending if spent + a projection (measured means x 1.25)
    would pass the budget. n_gen and n_judge are {flow: count}."""
    spent, rates = spent_and_rates(flows, variant)
    projected = 0.0
    for flow in flows:
        gen_rate, judge_rate = rates.get(flow, (None, None))
        if (n_gen.get(flow) and gen_rate is None) or (n_judge.get(flow) and judge_rate is None):
            print(f"budget: no measured cost yet for {flow}; run a small pilot first", file=sys.stderr)
            sys.exit(3)
        projected += 1.25 * ((gen_rate or 0) * n_gen.get(flow, 0) + (judge_rate or 0) * n_judge.get(flow, 0))
    print(f"budget: spent ${spent:.3f}, this step projected ${projected:.3f}, cap ${budget:.2f}")
    if spent + projected > budget:
        print("budget: stopping before sending; the cap would be passed", file=sys.stderr)
        sys.exit(3)


def run_batch(client, requests, pending_path, label, poll_s, progress):
    """Send `requests` ({custom_id: params}) as one batch, or re-attach to the
    batch recorded in pending_path. Returns {custom_id: result}."""
    if pending_path.exists():
        batch_id = json.loads(pending_path.read_text())["batch_id"]
        print(f"{label}: re-attaching to batch {batch_id}")
    else:
        batch = client.messages.batches.create(
            requests=[{"custom_id": cid, "params": params} for cid, params in requests.items()])
        batch_id = batch.id
        pending_path.write_text(json.dumps({"batch_id": batch_id, "label": label, "created": now(),
                                            "custom_ids": sorted(requests)}))
        print(f"{label}: sent batch {batch_id} with {len(requests)} requests")
    start = time.time()
    while True:
        batch = client.messages.batches.retrieve(batch_id)
        c = batch.request_counts
        line = (f"{label}: {batch.processing_status}, {c.succeeded} ok, {c.errored} errored, "
                f"{c.processing} processing, {int(time.time() - start)}s")
        print(line, flush=True)
        progress.write_text(line + "\n")
        if batch.processing_status == "ended":
            break
        time.sleep(poll_s)
    results = {r.custom_id: r.result for r in client.messages.batches.results(batch_id)}
    pending_path.unlink()
    return results, batch_id


def fail_class(result):
    if result.type == "errored":
        err = getattr(result, "error", None)
        inner = getattr(err, "error", err)
        return "serving_error", f"{getattr(inner, 'type', '')}: {getattr(inner, 'message', '')}"[:300]
    return result.type, ""  # expired / canceled


def run(args):
    flows = list(app_harness.FLOWS) if args.flow == "both" else [args.flow]
    cases = load_cases()
    if args.split != "all":
        cases = [c for c in cases if c["split"] == args.split]
    if args.ids:
        wanted = set(args.ids.split(","))
        cases = [c for c in cases if c["id"] in wanted]
    if args.limit:
        cases = cases[:args.limit]
    index = {c["id"]: i for i, c in enumerate(load_cases())}
    by_id = {c["id"]: c for c in cases}
    if not args.dry_run:
        gate(flows, approve=False)
    stores = {flow: Store(flow, args.variant) for flow in flows}
    kws = {c["id"]: app_harness.keyword_results(c) for c in cases}

    # --- generation -------------------------------------------------------
    gen_requests, gen_meta = {}, {}
    for flow in flows:
        done = stores[flow].done()
        for c in cases:
            for rep in range(args.reps):
                if (c["id"], rep) in done or stores[flow].gen_path(c["id"], rep).exists():
                    continue
                params = app_harness.capture(flow, c, kws[c["id"]])
                if args.model:
                    params["model"] = args.model
                cid = f"g{FLOW_CODE[flow]}-{index[c['id']]:03d}-r{rep}"
                gen_requests[cid] = params
                gen_meta[cid] = (flow, c["id"], rep)
    print(f"generation: {len(gen_requests)} requests to send")
    if args.dry_run:
        for cid, params in list(gen_requests.items())[:2]:
            print(cid, {k: v for k, v in params.items() if k != "messages"},
                  len(params["messages"][0]["content"]), "chars")
        return
    import anthropic
    client = anthropic.Anthropic()
    pending = HILLCLIMB / f"_pending_gen_{args.variant}.json"
    progress = HILLCLIMB / f"_progress_{args.variant}.txt"
    if gen_requests and not pending.exists() and args.budget_usd:
        counts = defaultdict(int)
        for flow, _, _ in gen_meta.values():
            counts[flow] += 1
        check_budget(args.budget_usd, flows, args.variant, counts, counts)
    if gen_requests or pending.exists():
        results, batch_id = run_batch(client, gen_requests, pending, "generation", args.poll_s, progress)
        for cid, result in results.items():
            flow, case_id, rep = gen_meta.get(cid) or (None, None, None)
            if flow is None:  # re-attached batch from an earlier run with other filters
                code, idx, rep_s = cid[1], int(cid[3:6]), int(cid.split("-r")[1])
                flow = next(f for f, k in FLOW_CODE.items() if k == code)
                case_id, rep = load_cases()[idx]["id"], rep_s
            store = stores.get(flow) or Store(flow, args.variant)
            requested = (args.model or app_harness.capture(flow, by_id.get(case_id) or
                         next(c for c in load_cases() if c["id"] == case_id))["model"])
            if result.type != "succeeded":
                cls, detail = fail_class(result)
                store.append("errors.jsonl", {"prompt_id": case_id, "rep": rep, "stage": "generation",
                                              "failure_class": cls, "detail": detail, "batch_id": batch_id,
                                              "at": now()})
                continue
            message = result.message
            if message.model != requested:
                store.append("errors.jsonl", {"prompt_id": case_id, "rep": rep, "stage": "generation",
                                              "failure_class": "served_model_mismatch",
                                              "detail": f"asked {requested}, served {message.model}",
                                              "model": message.model, "usage": usage_dict(message),
                                              "batch_id": batch_id, "at": now()})
                continue
            store.gen_path(case_id, rep).write_text(json.dumps(
                {"batch_id": batch_id, "message": message.model_dump(mode="json")}, ensure_ascii=False))

    # --- grading ----------------------------------------------------------
    judge_requests, judge_meta = {}, {}
    for flow in flows:
        store, done = stores[flow], stores[flow].done()
        for c in cases:
            for rep in range(args.reps):
                path = store.gen_path(c["id"], rep)
                if (c["id"], rep) in done or not path.exists():
                    continue
                prepared = prepare(flow, c, rep, json.loads(path.read_text()), kws[c["id"]], args)
                if prepared["status"] != "ok":
                    store.append("results.jsonl", finish(prepared, None, None, None))
                    write_trace(store, prepared, None)
                    continue
                cid = f"j{FLOW_CODE[flow]}-{index[c['id']]:03d}-r{rep}"
                judge_requests[cid] = judge.request(flow, c, prepared["output"], kws[c["id"]],
                                                    prepared["excluded"])
                judge_meta[cid] = prepared
    pending = HILLCLIMB / f"_pending_judge_{args.variant}.json"
    if pending.exists() and not judge_requests:
        print("a judge batch is pending from an earlier run with other filters; re-run with the same "
              "filters to collect it", file=sys.stderr)
    if judge_requests:
        if pending.exists():
            pending_ids = set(json.loads(pending.read_text())["custom_ids"])
            if pending_ids != set(judge_requests):
                print("the pending judge batch covers different cases; collecting it anyway", file=sys.stderr)
        if not pending.exists() and args.budget_usd:
            counts = defaultdict(int)
            for prepared in judge_meta.values():
                counts[prepared["flow"]] += 1
            check_budget(args.budget_usd, flows, args.variant, {}, counts)
        results, batch_id = run_batch(client, judge_requests, pending, "judging", args.poll_s, progress)
        for cid, prepared in judge_meta.items():
            store = stores[prepared["flow"]]
            result = results.get(cid)
            if result is None or result.type != "succeeded":
                cls, detail = fail_class(result) if result else ("missing", "")
                store.append("errors.jsonl", {"prompt_id": prepared["case"]["id"], "rep": prepared["rep"],
                                              "stage": "judge", "failure_class": f"grader_{cls}",
                                              "detail": detail, "model": prepared["model"],
                                              "usage": prepared["usage"], "at": now()})
                continue
            message = result.message
            try:
                if message.model != judge.JUDGE_MODEL:
                    raise ValueError(f"judge served by {message.model}")
                if message.stop_reason != "end_turn":
                    raise ValueError(f"judge stop_reason {message.stop_reason}")
                verdicts, reasons = judge.parse(prepared["flow"], message)
            except (ValueError, KeyError, TypeError) as exc:
                store.append("errors.jsonl", {"prompt_id": prepared["case"]["id"], "rep": prepared["rep"],
                                              "stage": "judge", "failure_class": "grader_error",
                                              "detail": str(exc)[:300], "model": prepared["model"],
                                              "usage": prepared["usage"], "judge_model": message.model,
                                              "judge_usage": usage_dict(message), "at": now()})
                continue
            row = finish(prepared, verdicts, reasons, message)
            store.append("results.jsonl", row)
            write_trace(store, prepared, message)
    summary(flows, args.variant)


def prepare(flow, case, rep, saved, kw, args):
    import anthropic
    message = anthropic.types.Message.model_validate(saved["message"])
    raw = ai_analyzer.first_text(message)
    _, excluded = ai_analyzer._recommendation_context(kw)
    prepared = {"flow": flow, "case": case, "rep": rep, "raw": raw, "model": message.model,
                "usage": usage_dict(message), "stop_reason": message.stop_reason, "excluded": excluded,
                "kw": kw, "gen_batch": saved["batch_id"],
                "prompt": app_harness.capture(flow, case, kw)["messages"][0]["content"]}
    if message.stop_reason == "max_tokens":
        prepared["status"] = "truncated"
    elif message.stop_reason == "refusal":
        prepared["status"] = "refusal"
    else:
        prepared["status"] = "ok"
    prepared["output"] = app_harness.replay(flow, case, message, kw)
    if flow == "scan-suggestions":
        found, notes, extra = checks.scan_checks(prepared["output"], raw, case, kw, excluded)
    else:
        found, notes, extra = checks.cover_checks(prepared["output"], case)
    prepared.update(checks=found, notes=notes, new_numbers=extra)
    return prepared


def finish(prepared, verdicts, reasons, judge_message):
    flow = prepared["flow"]
    grade = {k: float(v) for k, v in prepared["checks"].items()}
    explanation = {}
    if prepared["notes"]:
        for key in CHECK_METRICS[flow]:
            if not prepared["checks"].get(key, True):
                explanation[key] = "; ".join(prepared["notes"])
    for key in JUDGE_METRICS[flow]:
        grade[key] = float(verdicts[key]) if verdicts else 0.0
        if reasons:
            explanation[key] = reasons[key]
    grade["pass"] = float(all(grade[k] for k in PASS_PARTS[flow]))
    grade["quality"] = round(sum(grade[k] for k in JUDGE_METRICS[flow]) / len(JUDGE_METRICS[flow]), 3)
    grade["new_numbers"] = float(len(prepared["new_numbers"]))
    case = prepared["case"]
    judge_usage = usage_dict(judge_message) if judge_message else None
    judge_model = judge_message.model if judge_message else None
    gen_cost = cost(prepared["model"], prepared["usage"])
    judge_cost = cost(judge_model, judge_usage) if judge_message else 0.0
    return {
        "prompt_id": f"{case['id']}", "prompt": prepared["prompt"],
        "tags": [case["variant"], case["kind"], case["split"]], "split": case["split"],
        "rep": prepared["rep"], "stop_reason": prepared["stop_reason"], "status": prepared["status"],
        "grade": grade, "explanation": explanation,
        "model": prepared["model"], "usage": prepared["usage"],
        "judge_model": judge_model, "judge_usage": judge_usage,
        "in_tokens": prepared["usage"]["input_tokens"], "out_tokens": prepared["usage"]["output_tokens"],
        "cost_usd": round(gen_cost + judge_cost, 6), "gen_cost_usd": round(gen_cost, 6),
        "judge_cost_usd": round(judge_cost, 6),
        "meta": {"case_id": case["id"], "rep": prepared["rep"], "new_numbers": prepared["new_numbers"],
                 "excluded_terms": prepared["excluded"], "gen_batch": prepared["gen_batch"],
                 "source": case["source"], "at": now()},
    }


def write_trace(store, prepared, judge_message):
    case, rep = prepared["case"], prepared["rep"]
    output = prepared["output"]
    shown = (json.dumps(output, indent=1, ensure_ascii=False) if isinstance(output, dict) else str(output))
    turns = [
        {"role": "user", "content": prepared["prompt"]},
        {"role": "assistant", "content": prepared["raw"]},
        {"role": "tool_call", "name": "app_output", "content": f"{prepared['flow']} after the app's own parsing"},
        {"role": "tool_result", "content": shown},
    ]
    if judge_message is not None:
        text = next((b.text for b in judge_message.content if getattr(b, "type", "") == "text"), "")
        turns += [{"role": "tool_call", "name": "judge", "content": judge.JUDGE_MODEL},
                  {"role": "tool_result", "content": text}]
    (store.dir / "traces" / f"{case['id']}_rep{rep}.json").write_text(
        json.dumps(turns, indent=1, ensure_ascii=False))


def summary(flows, variant):
    for flow in flows:
        path = HILLCLIMB / flow / variant / "results.jsonl"
        if not path.exists():
            print(f"{flow}: no results yet")
            continue
        rows = [json.loads(line) for line in path.open() if line.strip()]
        errors_path = HILLCLIMB / flow / variant / "errors.jsonl"
        errors = [json.loads(line) for line in errors_path.open()] if errors_path.exists() else []
        ok = [r for r in rows if r["status"] == "ok"]
        print(f"\n{flow} / {variant}: {len(rows)} rows ({len(ok)} ok, "
              f"{sum(r['status'] == 'truncated' for r in rows)} truncated, "
              f"{sum(r['status'] == 'refusal' for r in rows)} refused), {len(errors)} failed attempts")
        for split in ("all", "train", "heldout"):
            chosen = [r for r in ok if split == "all" or r["split"] == split]
            if not chosen:
                continue
            per_case = defaultdict(list)
            for r in chosen:
                per_case[r["prompt_id"]].append(r["grade"]["pass"])
            means = [sum(v) / len(v) for v in per_case.values()]
            n = len(means)
            mean = sum(means) / n
            sd = math.sqrt(sum((m - mean) ** 2 for m in means) / (n - 1)) if n > 1 else 0.0
            half = 1.96 * sd / math.sqrt(n) if n > 1 else float("nan")
            cols = " ".join(f"{k}={100 * sum(r['grade'][k] for r in chosen) / len(chosen):.0f}%"
                            for k in CHECK_METRICS[flow] + JUDGE_METRICS[flow])
            print(f"  {split:8} pass {100 * mean:5.1f}% ±{100 * half:4.1f} (n={n} cases, {len(chosen)} rows)  {cols}")
        all_cost = sum(r["cost_usd"] for r in rows)
        err_cost = sum(cost(e["model"], e.get("usage")) + cost(e["judge_model"], e.get("judge_usage"))
                       if e.get("judge_model") else cost(e["model"], e.get("usage")) if e.get("model") else 0
                       for e in errors)
        outs = sorted(r["out_tokens"] for r in rows)
        print(f"  cost ${all_cost + err_cost:.3f} (generation ${sum(r['gen_cost_usd'] for r in rows):.3f}, "
              f"judge ${sum(r['judge_cost_usd'] for r in rows):.3f}, failed attempts ${err_cost:.3f}); "
              f"output tokens min/median/max {outs[0]}/{outs[len(outs) // 2]}/{outs[-1]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--flow", default="both", choices=["both", *app_harness.FLOWS])
    parser.add_argument("--variant", default="baseline")
    parser.add_argument("--reps", type=int, default=2)
    parser.add_argument("--split", default="all", choices=["all", "train", "heldout"])
    parser.add_argument("--ids", help="comma-separated case ids")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--model", help="override the generation model (default: whatever the app sends)")
    parser.add_argument("--poll-s", type=int, default=30)
    parser.add_argument("--budget-usd", type=float, default=6.0,
                        help="stop before a batch if spent plus projected cost would pass this (0 = no cap)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--approve-harness", action="store_true")
    args = parser.parse_args()
    if not args.variant == "baseline" and not (args.variant.startswith("v") and args.variant[1:].isdigit()):
        parser.error("variant must be 'baseline' or v<N>")
    if args.approve_harness:
        gate(list(app_harness.FLOWS) if args.flow == "both" else [args.flow], approve=True)
        return
    if args.summary:
        summary(list(app_harness.FLOWS) if args.flow == "both" else [args.flow], args.variant)
        return
    run(args)


if __name__ == "__main__":
    main()
