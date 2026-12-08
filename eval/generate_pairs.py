"""Build the synthetic scoring eval set through the Anthropic Message Batches API.

Every CV and job ad here is invented. No real CV, applicant or employer is used.

Run (from the repo root, in a separate venv so production pins stay untouched):
    python3 -m venv .venv-eval && .venv-eval/bin/pip install -r eval/requirements.txt
    .venv-eval/bin/python eval/generate_pairs.py estimate          # prints the request count and a cost ceiling, sends nothing
    .venv-eval/bin/python eval/generate_pairs.py submit            # sends the batch, writes eval/.batch_id
    .venv-eval/bin/python eval/generate_pairs.py collect           # waits for it, writes eval/pairs.raw.jsonl
    .venv-eval/bin/python eval/generate_pairs.py check-submit      # second, independent labelling of every pair
    .venv-eval/bin/python eval/generate_pairs.py check-collect     # writes eval/pairs.check.jsonl
    EVAL_SET=fresh ... (any command above)                         # held-out set: every other role, new ads, eval/pairs.fresh.*
    EVAL_SET=fresh2 ... (any command above)                        # final check: the other half of the roles, eval/pairs.fresh2.*

Credentials come from the environment (ANTHROPIC_API_KEY or an `ant auth login`
profile). Nothing here reads or prints a key.

Each request asks for one job ad and four CVs written against it:
  strong_literal   meets nearly every requirement, in the ad's own words
  strong_reworded  the same strength, but in abbreviations, synonyms and plain words (issue #31)
  partial          meets about half, and says plainly what it lacks
  career_changer   from another field, with real transferable skills
Each CV is labelled by the model that wrote it: which of the ad's requirements
the CV shows (counting equivalent wording), and a fair band for a keyword match
estimate. The labels never see ResumeRadar's output.

A second pass ("check") gives each pair to a fresh request that has not seen
the first labels and asks for its own band. Pairs where the two bands disagree
are held out of the gate for hand review (see eval/build_set.py).
"""
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = "claude-opus-5-5"
# Opus 5.5 list price is $4 in / $20 out per million tokens; batches are half that.
BATCH_PRICE_IN, BATCH_PRICE_OUT = 2.00, 10.00
MAX_TOKENS = 24000

# 50 roles: 20 technical, 25 non-technical, 5 mixed. Career changers are
# written into every family. Sectors are UK-flavoured on purpose.
ROLES = [
    # technical
    ("devops-engineer", "DevOps engineer", "tech"),
    ("backend-developer", "Backend software developer (Python)", "tech"),
    ("frontend-developer", "Frontend developer (React)", "tech"),
    ("fullstack-js", "Full-stack JavaScript developer", "tech"),
    ("data-engineer", "Data engineer", "tech"),
    ("data-analyst", "Data analyst", "tech"),
    ("ml-engineer", "Machine learning engineer", "tech"),
    ("cloud-engineer", "Cloud platform engineer", "tech"),
    ("sre", "Site reliability engineer", "tech"),
    ("security-analyst", "Cyber security analyst (SOC)", "tech"),
    ("pen-tester", "Penetration tester", "tech"),
    ("qa-automation", "QA automation engineer", "tech"),
    ("mobile-ios", "iOS developer", "tech"),
    ("java-developer", "Java developer (Spring Boot)", "tech"),
    ("dotnet-developer", ".NET / C# developer", "tech"),
    ("it-support", "IT support technician (1st/2nd line)", "tech"),
    ("network-engineer", "Network engineer", "tech"),
    ("database-admin", "Database administrator (PostgreSQL)", "tech"),
    ("solutions-architect", "Solutions architect", "tech"),
    ("scrum-master", "Scrum master / agile delivery lead", "tech"),
    # non-technical
    ("staff-nurse", "Registered staff nurse (adult ward)", "nontech"),
    ("primary-teacher", "Primary school teacher", "nontech"),
    ("retail-manager", "Retail store manager", "nontech"),
    ("accountant", "Management accountant", "nontech"),
    ("bookkeeper", "Bookkeeper", "nontech"),
    ("marketing-exec", "Digital marketing executive", "nontech"),
    ("hr-advisor", "HR advisor", "nontech"),
    ("warehouse-operative", "Warehouse operative (forklift)", "nontech"),
    ("chef-de-partie", "Chef de partie", "nontech"),
    ("paralegal", "Paralegal (conveyancing)", "nontech"),
    ("social-worker", "Children's social worker", "nontech"),
    ("electrician", "Domestic electrician", "nontech"),
    ("office-admin", "Office administrator", "nontech"),
    ("customer-service", "Customer service advisor (contact centre)", "nontech"),
    ("sales-exec", "B2B sales executive", "nontech"),
    ("logistics-coordinator", "Logistics coordinator", "nontech"),
    ("care-worker", "Domiciliary care worker", "nontech"),
    ("pharmacy-technician", "Pharmacy technician", "nontech"),
    ("site-manager", "Construction site manager", "nontech"),
    ("receptionist", "Dental receptionist", "nontech"),
    ("graphic-designer", "Graphic designer", "nontech"),
    ("recruiter", "Recruitment consultant", "nontech"),
    ("events-coordinator", "Events coordinator", "nontech"),
    ("teaching-assistant", "SEN teaching assistant", "nontech"),
    ("payroll-officer", "Payroll officer", "nontech"),
    # mixed
    ("product-manager", "Digital product manager", "mixed"),
    ("project-manager", "IT project manager (PRINCE2)", "mixed"),
    ("bi-analyst-nhs", "Business intelligence analyst (NHS trust)", "mixed"),
    ("ecommerce-manager", "E-commerce manager", "mixed"),
    ("technical-writer", "Technical writer", "mixed"),
]

VARIANTS = ["strong_literal", "strong_reworded", "partial", "career_changer"]

SYSTEM = """You write synthetic test data for a free CV checker. Everything you write is invented: no real people, no real employers (invent plausible company names), no real contact details, no real addresses beyond a UK town name.

The checker gives a keyword match estimate: how much of a job ad's stated requirements a CV visibly shows, counting equivalent wording (abbreviations, synonyms, plain-English descriptions of the same skill). It is not an employer's ATS score or a hiring prediction. Your labels are the ground truth the checker is tested against, so they must be careful and honest.

Rules for the job ad (250-450 words): realistic UK ad with a short intro, responsibilities, an essential requirements list and a desirable list. Use the field's normal vocabulary: named tools, qualifications, registrations, certifications and methods where the field has them, plus a few soft skills. Do not pad it with buzzwords.

Rules for each CV (200-400 words, plain text, typical CV sections):
- strong_literal: meets nearly every essential and most desirable requirements, using the ad's own words.
- strong_reworded: the same strength, but written the way real people write: abbreviations (K8s, JS, Postgres, GA4, QTS, NMC PIN), synonyms, and soft skills shown in plain words ("worked closely with the team", "sorted out problems", "careful and accurate"). Avoid the ad's exact phrasing where a natural alternative exists.
- partial: clearly meets about half of the essentials; for at least one essential it says plainly it lacks it ("no experience with X yet", "working towards Y").
- career_changer: someone from a different field moving into this role, with genuine transferable skills and maybe one or two directly relevant items (a course, a side project). Do not invent experience they would not have.

Labels for each CV:
- requirements: every distinct requirement in the ad (essential and desirable), each with category (technical_skill, certification_or_registration, education, soft_skill, experience_or_other), importance (essential or desirable), met (true only if the CV shows it, in any equivalent wording; a stated lack is false), and evidence (the shortest CV quote that shows it, or "" when not met).
- expected_low and expected_high: a fair band, 0 to 100 and at most 25 wide, for a keyword match estimate of this CV against this ad. Essentials count about twice as much as desirables.
- decline_ok: true only if the ad is mostly made of things a keyword list cannot capture, so a checker that says "not enough recognisable requirements to estimate" would be acting reasonably.
"""

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["job_title", "job_text", "cvs"],
    "properties": {
        "job_title": {"type": "string"},
        "job_text": {"type": "string"},
        "cvs": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["variant", "cv_text", "requirements", "expected_low", "expected_high", "decline_ok"],
                "properties": {
                    "variant": {"type": "string", "enum": VARIANTS},
                    "cv_text": {"type": "string"},
                    "requirements": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["requirement", "category", "importance", "met", "evidence"],
                            "properties": {
                                "requirement": {"type": "string"},
                                "category": {"type": "string", "enum": [
                                    "technical_skill", "certification_or_registration", "education",
                                    "soft_skill", "experience_or_other"]},
                                "importance": {"type": "string", "enum": ["essential", "desirable"]},
                                "met": {"type": "boolean"},
                                "evidence": {"type": "string"},
                            },
                        },
                    },
                    "expected_low": {"type": "integer"},
                    "expected_high": {"type": "integer"},
                    "decline_ok": {"type": "boolean"},
                },
            },
        },
    },
}


CHECK_SYSTEM = SYSTEM.split("Rules for the job ad")[0] + """You are given one job ad and one CV. Label the CV against the ad:
- requirements: every distinct requirement in the ad, as above (category, importance, met, evidence).
- expected_low and expected_high: a fair band, at most 25 wide, for a keyword match estimate. Essentials count about twice as much as desirables.
- decline_ok: true only if the ad is mostly made of things a keyword list cannot capture.
"""

CHECK_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["requirements", "expected_low", "expected_high", "decline_ok"],
    "properties": {key: SCHEMA["properties"]["cvs"]["items"]["properties"][key]
                   for key in ("requirements", "expected_low", "expected_high", "decline_ok")},
}
CHECK_MAX_TOKENS = 12000


# EVAL_SET=fresh makes a second, held-out set: every other role, with a new ad
# and new CVs, written to pairs.fresh.*. It is only ever scored, never tuned on.
# EVAL_SET=fresh2 does the same with the other half of the roles, for a final check.
EVAL_SET = os.environ.get("EVAL_SET", "")
FRESH = EVAL_SET in ("fresh", "fresh2")
PREFIX = f"pairs.{EVAL_SET}" if FRESH else "pairs"
BATCH_FILE, CHECK_BATCH_FILE = (f".{EVAL_SET}_batch_id", f".{EVAL_SET}_check_batch_id") if FRESH else (".batch_id", ".check_batch_id")
FRESH_ROLES = ROLES[1::2] if EVAL_SET == "fresh2" else ROLES[::2]


def build_requests():
    requests = []
    for slug, title, kind in (FRESH_ROLES if FRESH else ROLES):
        prompt = (f"Role: {title} ({kind}).\n"
                  f"Write one job ad for this role and four CVs against it, one of each variant, "
                  f"in this order: {', '.join(VARIANTS)}. Return JSON matching the schema.")
        if FRESH:
            prompt += ("\nThis is a second, independent ad: pick a different kind of employer, "
                       "location and set of requirements from the most obvious one, and new people for the CVs.")
        requests.append({
            "custom_id": slug,
            "params": {
                "model": MODEL,
                "max_tokens": MAX_TOKENS,
                "system": SYSTEM,
                "thinking": {"type": "adaptive"},
                "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
                "messages": [{"role": "user", "content": prompt}],
            },
        })
    return requests


def build_check_requests():
    rows = [json.loads(line) for line in open(HERE / f"{PREFIX}.raw.jsonl")]
    return [{
        "custom_id": row["id"],
        "params": {
            "model": MODEL,
            "max_tokens": CHECK_MAX_TOKENS,
            "system": CHECK_SYSTEM,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": CHECK_SCHEMA}},
            "messages": [{"role": "user", "content":
                          f"JOB AD\n{row['job_text']}\n\nCV\n{row['cv_text']}"}],
        },
    } for row in rows]


def check_submit():
    import anthropic
    requests = build_check_requests()
    _spend_check(2500 * len(requests) / 1e6 * BATCH_PRICE_IN + CHECK_MAX_TOKENS * len(requests) / 1e6 * BATCH_PRICE_OUT)
    batch = anthropic.Anthropic().messages.batches.create(requests=requests)
    (HERE / CHECK_BATCH_FILE).write_text(batch.id)
    print(f"submitted {batch.id}: {batch.processing_status}")


def check_collect():
    import anthropic
    client = anthropic.Anthropic()
    batch_id = (HERE / CHECK_BATCH_FILE).read_text().strip()
    while client.messages.batches.retrieve(batch_id).processing_status != "ended":
        time.sleep(60)
    rows, failed, usage_in, usage_out = [], [], 0, 0
    for result in client.messages.batches.results(batch_id):
        if result.result.type != "succeeded" or result.result.message.stop_reason != "end_turn":
            failed.append(result.custom_id)
            continue
        message = result.result.message
        usage_in += message.usage.input_tokens
        usage_out += message.usage.output_tokens
        data = json.loads(next(b.text for b in message.content if b.type == "text"))
        rows.append({"id": result.custom_id, **data})
    rows.sort(key=lambda row: row["id"])
    with open(HERE / f"{PREFIX}.check.jsonl", "w") as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
    cost = usage_in / 1e6 * BATCH_PRICE_IN + usage_out / 1e6 * BATCH_PRICE_OUT
    print(f"{len(rows)} checks written; failed: {failed or 'none'}; about ${cost:.2f}")


def estimate():
    requests = build_requests()
    # Ceiling, not a forecast: about 3k input tokens each, and every request
    # spending its whole max_tokens (output plus thinking).
    tokens_in = 3000 * len(requests)
    tokens_out_typical = 12000 * len(requests)
    tokens_out_ceiling = MAX_TOKENS * len(requests)
    cost = lambda out: tokens_in / 1e6 * BATCH_PRICE_IN + out / 1e6 * BATCH_PRICE_OUT
    print(f"{len(requests)} requests -> {len(requests) * len(VARIANTS)} labelled pairs")
    print(f"generate: typical ~${cost(tokens_out_typical):.2f}, ceiling ${cost(tokens_out_ceiling):.2f}")
    pairs = len(requests) * len(VARIANTS)
    check_in, check_typical, check_ceiling = 2500 * pairs, 5000 * pairs, CHECK_MAX_TOKENS * pairs
    check_cost = lambda out: check_in / 1e6 * BATCH_PRICE_IN + out / 1e6 * BATCH_PRICE_OUT
    print(f"check: typical ~${check_cost(check_typical):.2f}, ceiling ${check_cost(check_ceiling):.2f}")


def _spend_check(ceiling):
    """Refuse a batch whose worst case is over EVAL_SPEND_CAP_USD (default $20)."""
    cap = float(os.environ.get("EVAL_SPEND_CAP_USD", "20"))
    if ceiling > cap:
        sys.exit(f"refused: worst case ${ceiling:.2f} is over the ${cap:.2f} cap (set EVAL_SPEND_CAP_USD)")


def submit():
    import anthropic
    requests = build_requests()
    _spend_check(3000 * len(requests) / 1e6 * BATCH_PRICE_IN + MAX_TOKENS * len(requests) / 1e6 * BATCH_PRICE_OUT)
    client = anthropic.Anthropic()
    batch = client.messages.batches.create(requests=requests)
    (HERE / BATCH_FILE).write_text(batch.id)
    print(f"submitted {batch.id}: {batch.processing_status}")


def collect():
    import anthropic
    client = anthropic.Anthropic()
    batch_id = (HERE / BATCH_FILE).read_text().strip()
    while True:
        batch = client.messages.batches.retrieve(batch_id)
        if batch.processing_status == "ended":
            break
        print(f"{batch.processing_status}: {batch.request_counts.processing} still processing")
        time.sleep(60)
    rows, failed, usage_in, usage_out = [], [], 0, 0
    kinds = {slug: kind for slug, _, kind in ROLES}
    for result in client.messages.batches.results(batch_id):
        if result.result.type != "succeeded":
            failed.append((result.custom_id, result.result.type))
            continue
        message = result.result.message
        usage_in += message.usage.input_tokens
        usage_out += message.usage.output_tokens
        if message.stop_reason != "end_turn":
            failed.append((result.custom_id, message.stop_reason))
            continue
        data = json.loads(next(b.text for b in message.content if b.type == "text"))
        for cv in data["cvs"]:
            rows.append({
                "id": f"{result.custom_id}--{cv['variant']}",
                "family": result.custom_id,
                "kind": kinds[result.custom_id],
                "variant": cv["variant"],
                "job_title": data["job_title"],
                "job_text": data["job_text"],
                "cv_text": cv["cv_text"],
                "requirements": cv["requirements"],
                "expected_low": cv["expected_low"],
                "expected_high": cv["expected_high"],
                "decline_ok": cv["decline_ok"],
            })
    rows.sort(key=lambda row: row["id"])
    with open(HERE / f"{PREFIX}.raw.jsonl", "w") as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
    cost = usage_in / 1e6 * BATCH_PRICE_IN + usage_out / 1e6 * BATCH_PRICE_OUT
    print(f"{len(rows)} pairs written; failed: {failed or 'none'}")
    print(f"actual usage: {usage_in} in, {usage_out} out, about ${cost:.2f}")


if __name__ == "__main__":
    {"estimate": estimate, "submit": submit, "collect": collect,
     "check-submit": check_submit, "check-collect": check_collect}[sys.argv[1] if len(sys.argv) > 1 else "estimate"]()
