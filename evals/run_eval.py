"""Evaluation harness and frugality table for Fournil (Task 25, spec 8.2).

Runs the 8 Fournil transcripts through the real Verbatim pipeline with one model profile, then
scores what the pipeline produced against `data/fournil/ground_truth.yaml`. Every number in the
report is measured: cards and coaching notes come from the run's database, tokens / calls /
latency / providers from its RunLog, rejected drafts from the extraction step's own counts.
No profile has built-in results; a profile that cannot reach its models fails.

Usage:
    python evals/run_eval.py --profile groq|local|local-small
    python evals/run_eval.py --frugality-table     # table from the result files already written

Profiles:
    groq         Groq free tier (needs VERBATIM_GROQ_API_KEY); Ollama only if Groq fails.
    local        Ollama only (VERBATIM_OFFLINE=1) with the default local models.
    local-small  Ollama only with smaller models (qwen3:4b strong).
"""

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
for p in (ROOT, BACKEND, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from evals.metrics import (
    coaching_recall,
    extraction_scores,
    level_scores,
    match_cards,
    stance_accuracy,
    verdict_accuracy,
)
from fournil_pipeline import (
    FOURNIL,
    FournilRun,
    PipelineUnavailable,
    run_fournil,
)

RESULTS_DIR = ROOT / "evals" / "results"
WORK_DIR = ROOT / "evals" / "work"

# Only routing and model choice live here: never a result.
PROFILES: dict[str, dict[str, Any]] = {
    "groq": {"offline": False, "models": None},
    "local": {"offline": True, "models": None},
    "local-small": {
        "offline": True,
        "models": {"strong": "qwen3:4b", "fast": "llama3.2:3b", "second": "gemma3:4b"},
    },
}

TARGETS = {"extraction_recall": 0.80, "level_within_one": 0.85, "tokens_per_interview": 15000}


def _apply_models(models: dict[str, str] | None) -> None:
    if not models:
        return
    from verbatim.llm.providers import REGISTRY

    for role, model in models.items():
        REGISTRY["ollama"].models[role] = [model]  # type: ignore[index]


def _db_facts(run: FournilRun) -> dict[str, Any]:
    """Cards, notes, verdicts and usage as the pipeline stored them."""
    from sqlmodel import Session, select

    from verbatim.config import Thresholds
    from verbatim.db import make_engine
    from verbatim.domain import ParsedTurn, Speaker
    from verbatim.evidence.grounding import ground_quote
    from verbatim.judgment import verdict as verdict_engine
    from verbatim.models import (
        CoachingNote,
        EvidenceCard,
        Hypothesis,
        Interview,
        RunLog,
        Turn,
    )

    gt = yaml.safe_load((FOURNIL / "ground_truth.yaml").read_text(encoding="utf-8"))
    engine = make_engine(run.db_path)
    name_by_id = {o.interview_id: o.name for o in run.outcomes}
    try:
        with Session(engine) as s:
            hyps = {h.id: h for h in s.exec(select(Hypothesis))}
            code_by_id = {hid: h.code for hid, h in hyps.items()}
            turns_by_iv: dict[int, list[ParsedTurn]] = {}
            for t in s.exec(select(Turn).order_by(Turn.interview_id, Turn.idx)):
                turns_by_iv.setdefault(t.interview_id, []).append(
                    ParsedTurn(t.idx, Speaker(t.speaker), None, t.start_s, t.end_s, t.text_pseudo)
                )

            predicted = [
                {
                    "interview": name_by_id.get(c.interview_id),
                    "char_start": c.char_span[0],
                    "char_end": c.char_span[1],
                    "quote": c.quote,
                    "hypothesis": code_by_id.get(c.hypothesis_id),
                    "stance": c.stance,
                    "level": int(c.level),
                }
                for c in s.exec(select(EvidenceCard))
            ]

            # Truth spans are located in the pipeline's own (pseudonymised) turns, the text the
            # predicted spans point into. A truth quote the pipeline's text no longer contains
            # verbatim is reported, never silently dropped.
            id_by_name = {o.name: o.interview_id for o in run.outcomes}
            truth, unlocatable = [], []
            for c in gt["cards"]:
                turns = turns_by_iv.get(id_by_name.get(c["interview"], -1), [])
                g = ground_quote(c["quote"], turns, [t.idx for t in turns]) if turns else None
                if g is None or not g.ok or g.char_start is None or g.char_end is None:
                    unlocatable.append(c["quote"][:60])
                    start, end = 0, 0
                else:
                    start, end = g.char_start, g.char_end
                truth.append(
                    {
                        "interview": c["interview"], "char_start": start, "char_end": end,
                        "quote": c["quote"], "hypothesis": c["hypothesis"],
                        "stance": c["stance"], "level": int(c["level"]),
                    }
                )  # fmt: skip

            notes = [
                {"interview": name_by_id.get(n.interview_id), "kind": n.kind, "quote": n.quote}
                for n in s.exec(select(CoachingNote))
            ]

            t = Thresholds()
            cards = verdict_engine.load_card_views(s, run.project_id)
            metas = verdict_engine.load_interview_metas(s, run.project_id)
            verdicts = {
                h.code: verdict_engine.compute_verdict(
                    cards, metas, h.id or 0, h.k_threshold, t
                ).verdict.value
                for h in hyps.values()
            }

            runs = list(s.exec(select(RunLog)))
            n_interviews = len(list(s.exec(select(Interview))))
    finally:
        engine.dispose()

    providers: dict[str, int] = {}
    for r in runs:
        key = f"{r.provider}:{r.model}"
        providers[key] = providers.get(key, 0) + 1
    live = [r for r in runs if not r.cache_hit]
    return {
        "gt": gt,
        "predicted": predicted,
        "truth": truth,
        "unlocatable_truth": unlocatable,
        "notes": notes,
        "verdicts": verdicts,
        "providers": providers,
        "fallbacks": sum(1 for r in runs if getattr(r, "fallback_from", None)),
        "tokens": sum(r.tokens_in + r.tokens_out for r in runs),
        "calls": len(runs),
        "live_latency_ms": sum(r.latency_ms for r in live),
        "n_interviews": n_interviews,
    }


def evaluate_profile(
    profile: str,
    keep_db: bool = False,
    *,
    interviews: list[str] | None = None,
    http_client_factory: Any = None,
) -> dict[str, Any]:
    if profile not in PROFILES:
        raise ValueError(f"Unknown profile: {profile} (choose from {', '.join(PROFILES)})")
    spec = PROFILES[profile]
    _apply_models(spec["models"])
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    run = run_fournil(
        WORK_DIR / f"{profile}.db", offline=spec["offline"], interviews=interviews,
        http_client_factory=http_client_factory,
    )
    facts = _db_facts(run)
    if not keep_db:
        run.db_path.unlink(missing_ok=True)

    pred, truth = facts["predicted"], facts["truth"]
    pairs = match_cards(pred, truth)
    ext = extraction_scores(pairs, len(pred), len(truth))
    lvl = level_scores(pairs)
    fr_pred = [c for c in pred if c["interview"] == "interview_08"]
    fr_truth = [c for c in truth if c["interview"] == "interview_08"]
    fr_pairs = match_cards(fr_pred, fr_truth)

    rejected = sum(o.rejected_drafts for o in run.outcomes)
    accepted = sum(o.accepted_drafts for o in run.outcomes)
    n = max(1, facts["n_interviews"])
    tokens_per_interview = round(facts["tokens"] / n)
    return {
        "profile": profile,
        "date": dt.date.today().isoformat(),
        "measured": True,
        "providers_used": facts["providers"],
        "fallbacks": facts["fallbacks"],
        "interviews": [
            {"name": o.name, "status": o.status, "error": o.error, "seconds": o.seconds,
             "cards": o.accepted_drafts, "rejected_drafts": o.rejected_drafts}
            for o in run.outcomes
        ],
        "n_predicted_cards": len(pred),
        "n_truth_cards": len(truth),
        "unlocatable_truth_quotes": facts["unlocatable_truth"],
        "extraction": ext,
        "level": lvl,
        "stance_accuracy": stance_accuracy(pairs),
        "verdict_accuracy": verdict_accuracy(facts["verdicts"], facts["gt"]["verdicts"]),
        "verdicts": facts["verdicts"],
        "coaching_recall": coaching_recall(facts["notes"], facts["gt"]["coaching"]),
        # Drafts whose quote was not found verbatim; they never reach the board.
        "rejected_draft_rate": round(rejected / max(1, rejected + accepted), 4),
        "tokens_per_interview": tokens_per_interview,
        "calls_per_interview": round(facts["calls"] / n, 1),
        "latency_ms_per_interview": round(facts["live_latency_ms"] / n),
        "french_interview_08": {
            "extraction": extraction_scores(fr_pairs, len(fr_pred), len(fr_truth)),
            "level": level_scores(fr_pairs),
        },
        "targets": {
            "extraction_recall_met": ext["recall"] >= TARGETS["extraction_recall"],
            "level_within_one_met": lvl["within_one"] >= TARGETS["level_within_one"],
            "tokens_per_interview_met": tokens_per_interview <= TARGETS["tokens_per_interview"],
        },
    }


def _ok(flag: bool) -> str:
    return "PASS" if flag else "MISS"


def render_profile_markdown(res: dict[str, Any]) -> str:
    t = res["targets"]
    providers = ", ".join(f"`{k}` ×{v}" for k, v in sorted(res["providers_used"].items()))
    failed = [i for i in res["interviews"] if i["status"] != "done"]
    lines = [
        f"# Evaluation results — `{res['profile']}` ({res['date']})",
        "",
        "Measured by `evals/run_eval.py`: the real pipeline ran on the 8 Fournil transcripts.",
        "",
        f"- **Models called:** {providers or 'none'} (fallbacks: {res['fallbacks']})",
        f"- **Interviews finished:** {len(res['interviews']) - len(failed)} / {len(res['interviews'])}",
        f"- **Cards:** {res['n_predicted_cards']} produced, {res['n_truth_cards']} in ground truth",
        (
            "- **Rejected drafts** (quote not found verbatim, never shown): "
            f"`{res['rejected_draft_rate']:.2%}`"
        ),
        "",
        "| Metric | Value | Target | Status |",
        "|---|---:|---:|---|",
        f"| Extraction precision | {res['extraction']['precision']:.2f} | — | — |",
        f"| Extraction recall | {res['extraction']['recall']:.2f} | ≥ 0.80 | {_ok(t['extraction_recall_met'])} |",
        f"| Level exact | {res['level']['exact']:.2f} | — | — |",
        f"| Level within one | {res['level']['within_one']:.2f} | ≥ 0.85 | {_ok(t['level_within_one_met'])} |",
        f"| Stance accuracy | {res['stance_accuracy']:.2f} | — | — |",
        f"| Verdict accuracy (H1–H3) | {res['verdict_accuracy']:.2f} | 1.00 | {_ok(res['verdict_accuracy'] == 1.0)} |",
        f"| Coaching recall | {res['coaching_recall']:.2f} | — | — |",
        f"| Tokens per interview | {res['tokens_per_interview']:,} | ≤ 15,000 | {_ok(t['tokens_per_interview_met'])} |",
        f"| Calls per interview | {res['calls_per_interview']} | — | — |",
        f"| Model latency per interview (ms) | {res['latency_ms_per_interview']:,} | — | — |",
        "",
        "## French interview (08)",
        "",
        f"- Extraction recall: `{res['french_interview_08']['extraction']['recall']:.2f}`",
        f"- Level within one: `{res['french_interview_08']['level']['within_one']:.2f}`",
        "",
        "## Computed verdicts",
        "",
        *[f"- **{code}:** {v}" for code, v in sorted(res["verdicts"].items())],
        "",
    ]
    if failed:
        lines += ["## Failed interviews", ""]
        lines += [f"- `{i['name']}`: {i['error']}" for i in failed] + [""]
    if res["unlocatable_truth_quotes"]:
        lines += ["## Ground-truth quotes not found in the pipeline's text", ""]
        lines += [f"- {q}…" for q in res["unlocatable_truth_quotes"]] + [""]
    return "\n".join(lines)


def write_frugality_table() -> Path:
    """The comparison table from the latest measured result file of each profile."""
    latest: dict[str, dict[str, Any]] = {}
    for path in sorted(RESULTS_DIR.glob("*.json")):
        res = json.loads(path.read_text(encoding="utf-8"))
        if res.get("measured"):
            latest[res["profile"]] = res
    out = RESULTS_DIR / "FRUGALITY.md"
    lines = ["# Frugality and model-size comparison on Fournil", ""]
    if not latest:
        lines.append("No measured runs yet. Run `make eval PROFILE=groq` (or `local`) first.")
    else:
        lines += [
            "| Profile | Models called | Recall | Level within 1 | Verdict acc. | Tokens / interview | Calls / interview | Latency / interview (ms) | Date |",
            "|---|---|---:|---:|---:|---:|---:|---:|---|",
        ]
        for prof, r in latest.items():
            models = ", ".join(sorted(r["providers_used"]))
            lines.append(
                f"| `{prof}` | {models} | {r['extraction']['recall']:.2f} | "
                f"{r['level']['within_one']:.2f} | {r['verdict_accuracy']:.2f} | "
                f"{r['tokens_per_interview']:,} | {r['calls_per_interview']} | "
                f"{r['latency_ms_per_interview']:,} | {r['date']} |"
            )
    lines.append("")
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure the real pipeline on Fournil.")
    parser.add_argument("--profile", default="groq", choices=sorted(PROFILES))
    parser.add_argument("--frugality-table", action="store_true")
    parser.add_argument("--keep-db", action="store_true", help="keep the run's database")
    args = parser.parse_args()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    if args.frugality_table:
        print(f"Wrote {write_frugality_table()}")
        return
    try:
        res = evaluate_profile(args.profile, keep_db=args.keep_db)
    except PipelineUnavailable as exc:
        raise SystemExit(str(exc)) from None
    stem = f"{res['date']}_{args.profile}"
    (RESULTS_DIR / f"{stem}.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    (RESULTS_DIR / f"{stem}.md").write_text(render_profile_markdown(res), encoding="utf-8")
    write_frugality_table()
    print(f"Wrote {RESULTS_DIR / (stem + '.md')}")


if __name__ == "__main__":
    main()
