"""Hosted sandbox mode (Task 22): session isolation, upload block, live-run cap, BYO key redaction."""

import logging
import os
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from helpers import FIXTURES
from pipeline.stubs import PipelineStub, make_interview, make_project
from sqlmodel import Session

from verbatim.api.deps import get_interview_graph, get_llm_client
from verbatim.api.main import app
from verbatim.api.sandbox import cleanup_sandboxes
from verbatim.config import Settings, get_settings
from verbatim.db import init_db, make_engine
from verbatim.models import EvidenceCard
from verbatim.pipeline.interview_graph import build_interview_graph, open_checkpointer


def sid() -> str:
    return str(uuid.uuid4())


@pytest.fixture
def hosted_api(tmp_path):
    seed_path = tmp_path / "demo_seed.db"
    seed_eng = make_engine(seed_path)
    init_db(seed_eng)
    pid = make_project(seed_eng)
    iid = make_interview(seed_eng, pid, status="done")
    with Session(seed_eng) as s:
        s.add(EvidenceCard(id=1, interview_id=iid, turn_ids=[1], quote="we bin 40 baguettes",
                           char_span=[0, 19], stance="supports", level=4, model="m", prompt_version="1"))
        s.commit()
    seed_eng.dispose()

    extras_dir = tmp_path / "extra"
    extras_dir.mkdir()
    for n in (1, 2, 3):
        (extras_dir / f"extra_{n}.vtt").write_bytes((FIXTURES / "zoom.vtt").read_bytes())

    settings = Settings(
        _env_file=None,
        mode="hosted",
        demo_seed_path=seed_path,
        sandboxes_dir=tmp_path / "sandboxes",
        uploads_dir=tmp_path / "uploads",
        checkpoint_db_path=tmp_path / "checkpoints.db",
        extras_dir=extras_dir,
    )
    saver = open_checkpointer(settings.checkpoint_db_path)
    graph = build_interview_graph(saver)
    llm = PipelineStub()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_llm_client] = lambda: llm
    app.dependency_overrides[get_interview_graph] = lambda: graph
    client = TestClient(app)
    client.sandboxes_dir = settings.sandboxes_dir  # type: ignore[attr-defined]
    yield client
    app.dependency_overrides.clear()
    saver.conn.close()


def _headers(session_id: str, groq_key: str | None = None) -> dict[str, str]:
    h = {"X-Verbatim-Session": session_id}
    if groq_key:
        h["X-Groq-Key"] = groq_key
    return h


def test_missing_or_invalid_session_header_returns_400(hosted_api):
    assert hosted_api.get("/api/projects").status_code == 400
    assert hosted_api.get("/api/projects", headers={"X-Verbatim-Session": "not-a-uuid"}).status_code == 400


def test_sessions_are_isolated(hosted_api):
    a, b = sid(), sid()
    r = hosted_api.post("/api/cards/1/review", json={"action": "reject", "reason": "x"}, headers=_headers(a))
    assert r.status_code == 200 and r.json()["founder_status"] == "rejected"
    card_b = hosted_api.get("/api/cards/1", headers=_headers(b)).json()
    assert card_b["founder_status"] == "pending"


def test_uploads_forbidden_in_hosted(hosted_api):
    s = sid()
    data = (FIXTURES / "zoom.vtt").read_bytes()
    r = hosted_api.post(
        "/api/projects/1/interviews",
        data={"pseudonym": "P", "segment": "bakers", "consent": "true"},
        files={"file": ("zoom.vtt", data)},
        headers=_headers(s),
    )
    assert r.status_code == 403
    assert r.json()["detail"] == "Uploads are available in the local install — see README"
    p = hosted_api.post(
        "/api/projects/1/interviews/paste",
        json={"text": "Rohan: hi\nMarie: hello", "pseudonym": "P", "segment": "bakers", "consent": True},
        headers=_headers(s),
    )
    assert p.status_code == 403


def test_live_run_cap_and_byo(hosted_api):
    s = sid()
    r1 = hosted_api.post("/api/demo/live-run", json={"extra_id": 1}, headers=_headers(s))
    assert r1.status_code == 202
    r2 = hosted_api.post("/api/demo/live-run", json={"extra_id": 2}, headers=_headers(s))
    assert r2.status_code == 429
    assert r2.json()["detail"] == "Live run limit reached — add your own free Groq key to continue"
    r3 = hosted_api.post(
        "/api/demo/live-run", json={"extra_id": 2}, headers=_headers(s, groq_key="gsk_test_key")
    )
    assert r3.status_code == 202


def test_byo_key_never_logged_or_persisted(hosted_api, caplog):
    s = sid()
    secret = "gsk_secret_123"
    with caplog.at_level(logging.INFO):
        hosted_api.post("/api/demo/live-run", json={"extra_id": 1}, headers=_headers(s, groq_key=secret))
        logging.getLogger().info("header was %s", secret)
    assert secret not in caplog.text
    for db_file in hosted_api.sandboxes_dir.glob("*.db"):
        assert secret.encode() not in db_file.read_bytes()


def test_cleanup_deletes_old(tmp_path):
    now = time.time()
    old = tmp_path / "old.db"
    new = tmp_path / "new.db"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    os.utime(old, (now - 25 * 3600, now - 25 * 3600))
    os.utime(new, (now - 3600, now - 3600))
    cleanup_sandboxes(tmp_path, now=now)
    assert not old.exists() and new.exists()


def test_get_may_pass_the_session_as_a_query_parameter(hosted_api):
    s = sid()
    assert hosted_api.get(f"/api/projects?session={s}").status_code == 200
    assert hosted_api.post(f"/api/projects?session={s}", json={}).status_code == 400


def test_cors_preflight_allows_the_frontend_origin(hosted_api):
    r = hosted_api.options(
        "/api/projects",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-verbatim-session,x-groq-key",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
