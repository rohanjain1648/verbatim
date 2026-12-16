"""The Fournil runner drives the real graph and the eval scores what the graph stored.

The model is a mock transport here: these tests check the plumbing (cards, run log, rejected
drafts, metrics read from the run's database), never the numbers a real model would get.
"""

import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from fournil_pipeline import run_fournil, split_pseudonym

GOOD = "we throw away around 45 baguettes every evening"
INVENTED = "we would happily pay 100 euros a month for this"


def _handler(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    system = body["messages"][0]["content"]
    if '"cards"' in system or "extract" in system.lower():
        card = {
            "turn_ids": [1], "hypothesis": "H1", "stance": "supports", "level": 4,
            "kinds": ["behaviour"], "rationale": "Past behaviour.", "confidence": 0.9,
        }  # fmt: skip
        reply = {"cards": [{**card, "quote": GOOD}, {**card, "quote": INVENTED}]}
    elif '"classifications"' in system:
        reply = {"classifications": []}
    elif '"checks"' in system:
        reply = {"checks": []}
    else:
        reply = {"hypothesis": "H1", "stance": "supports", "level": 4, "confidence": 0.9,
                 "rationale": "ok"}  # fmt: skip
    return httpx.Response(200, json={
        "id": "x", "object": "chat.completion", "created": 0, "model": body["model"],
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": json.dumps(reply)}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
    })  # fmt: skip


def test_split_pseudonym_keeps_the_name_out_of_the_label():
    assert split_pseudonym("Baker A (Claire)") == ("Baker A", "Claire")
    assert split_pseudonym("Baker B") == ("Baker B", None)


def test_run_fournil_stores_only_grounded_cards_and_real_usage(tmp_path, monkeypatch):
    monkeypatch.setenv("VERBATIM_GROQ_API_KEY", "gsk_test")
    from sqlmodel import Session, select

    from verbatim.db import make_engine
    from verbatim.models import EvidenceCard, Hypothesis, Interview, RunLog

    run = run_fournil(
        tmp_path / "run.db",
        interviews=["interview_01"],
        log=lambda *_: None,
        http_client_factory=lambda provider: httpx.Client(transport=httpx.MockTransport(_handler)),
    )
    assert [o.status for o in run.outcomes] == ["done"]
    assert run.outcomes[0].rejected_drafts >= 1  # the invented quote never reaches the board
    engine = make_engine(run.db_path)
    with Session(engine) as s:
        quotes = [c.quote for c in s.exec(select(EvidenceCard))]
        interview = s.exec(select(Interview)).one()
        runs = list(s.exec(select(RunLog)))
        hyps = list(s.exec(select(Hypothesis)))
    engine.dispose()
    assert quotes and all(INVENTED not in q for q in quotes)
    assert interview.pseudonym == "Baker A"
    assert runs and all(r.prompt_version != "1+seed" for r in runs)
    assert all(h.locked_at is not None for h in hyps)  # locked by the first analysis


def test_eval_scores_what_the_pipeline_stored(tmp_path, monkeypatch):
    monkeypatch.setenv("VERBATIM_GROQ_API_KEY", "gsk_test")
    from evals import run_eval

    monkeypatch.setattr(run_eval, "WORK_DIR", tmp_path)
    res = run_eval.evaluate_profile(
        "groq",
        interviews=["interview_01"],
        http_client_factory=lambda provider: httpx.Client(transport=httpx.MockTransport(_handler)),
    )
    assert res["measured"] is True
    assert res["n_predicted_cards"] >= 1
    assert res["extraction"]["precision"] == 1.0  # the one grounded card matches the truth
    assert res["rejected_draft_rate"] > 0
    assert res["tokens_per_interview"] > 0 and res["providers_used"]
    assert "Measured by" in run_eval.render_profile_markdown(res)
