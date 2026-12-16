"""Generate the runtime model & token disclosure table from a seeded SQLite database (Task 32).

Usage:
    python scripts/disclosure_stats.py data/demo_seed.db
"""

import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sqlmodel import Session, select

from verbatim.db import make_engine
from verbatim.llm.providers import MODEL_IDS
from verbatim.models import RunLog

PLAN_BY_PROVIDER = {
    "groq": "free tier",
    "ollama": "open-weight",
}

ROLE_BY_STEP = {
    "extract": "strong",
    "verdict_narrative": "strong",
    "narrative": "strong",
    "steelman": "strong",
    "challenge": "strong",
    "next_interview": "strong",
    "second_opinion": "second",
    "speaker_label": "fast",
    "classify_questions": "fast",
    "followup_check": "fast",
    "followup_email": "fast",
    "hypothesis_lint": "fast",
    "translate": "fast",
}


def _infer_role(provider: str, model: str, step: str) -> str:
    for role, mid in (MODEL_IDS.get(provider) or {}).items():
        if mid == model:
            return role
    return ROLE_BY_STEP.get(step, "strong")


def disclosure_stats(db_path: Path) -> str:
    engine = make_engine(Path(db_path))
    try:
        with Session(engine) as session:
            rows = list(session.exec(select(RunLog)).all())
    finally:
        engine.dispose()

    grouped: dict[tuple[str, str, str], dict[int, tuple[int, int]]] = defaultdict(
        lambda: defaultdict(lambda: (0, 0))
    )
    totals: dict[tuple[str, str, str], list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        key = (r.provider or "groq", r.model or "unknown", _infer_role(r.provider, r.model, r.step))
        totals[key][0] += 1
        totals[key][1] += r.tokens_in + r.tokens_out
        iid = r.interview_id or 0
        c, tok = grouped[key][iid]
        grouped[key][iid] = (c + 1, tok + r.tokens_in + r.tokens_out)

    lines = [
        "| Provider | Model | Role | Plan | Calls / 6-Interview Run (median) | Tokens / 6-Interview Run (median) | Cost |",
        "|---|---|---|---|---:|---:|---:|",
    ]
    for (provider, model, role), (total_calls, total_tokens) in sorted(totals.items()):
        per_iv = list(grouped[(provider, model, role)].values())
        if per_iv:
            med_calls = round(median(c for c, _ in per_iv) * 6)
            med_tokens = round(median(t for _, t in per_iv) * 6)
        else:
            med_calls, med_tokens = total_calls, total_tokens
        plan = PLAN_BY_PROVIDER.get(provider, "open-weight")
        lines.append(
            f"| {provider} | `{model}` | {role} | {plan} | {med_calls} | {med_tokens:,} tokens | €0.00 |"
        )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "demo_seed.db"
    sys.stdout.write(disclosure_stats(target))
