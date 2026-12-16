"""Fixtures for the interviews API (Task 11b): the app wired to a throwaway setup and a stub LLM."""

import time
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from helpers import FIXTURES
from pipeline.stubs import PipelineStub, make_project
from sqlalchemy import Engine
from sqlmodel import Session, select

from verbatim import db
from verbatim.api.deps import get_interview_graph, get_llm_client
from verbatim.api.main import app
from verbatim.config import Settings, get_settings
from verbatim.llm.client import ProvidersExhausted
from verbatim.models import EvidenceCard
from verbatim.pipeline.interview_graph import build_interview_graph, open_checkpointer


@pytest.fixture
def api_engine(tmp_path, monkeypatch) -> Iterator[Engine]:
    eng = db.make_engine(tmp_path / "api.db")
    db.init_db(eng)
    monkeypatch.setattr(db, "engine_for_request", lambda request: eng)
    yield eng
    eng.dispose()


@pytest.fixture
def api_settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        uploads_dir=tmp_path / "uploads",
        checkpoint_db_path=tmp_path / "checkpoints.db",
    )


@pytest.fixture
def make_api(api_engine, api_settings) -> Iterator[Callable[[PipelineStub], TestClient]]:
    saver = open_checkpointer(api_settings.checkpoint_db_path)
    graph = build_interview_graph(saver)

    def make(llm: PipelineStub) -> TestClient:
        app.dependency_overrides[get_llm_client] = lambda: llm
        app.dependency_overrides[get_interview_graph] = lambda: graph
        app.dependency_overrides[get_settings] = lambda: api_settings
        client = TestClient(app)
        client.llm_spy = llm  # type: ignore[attr-defined]
        return client

    yield make
    app.dependency_overrides.clear()
    saver.conn.close()


@pytest.fixture
def client_api(make_api) -> TestClient:
    return make_api(PipelineStub())


@pytest.fixture
def client_api_spy(make_api) -> TestClient:
    return make_api(PipelineStub())


@pytest.fixture
def client_api_llm_breaks_once(make_api) -> TestClient:
    return make_api(PipelineStub(errors={"extract": [ProvidersExhausted("extract: exhausted")]}))


@pytest.fixture
def project(api_engine) -> int:
    return make_project(api_engine)


@pytest.fixture
def cards_for(api_engine) -> Callable[[int], list[EvidenceCard]]:
    def cards(interview_id: int) -> list[EvidenceCard]:
        with Session(api_engine) as session:
            query = select(EvidenceCard).where(EvidenceCard.interview_id == interview_id)
            return list(session.exec(query).all())

    return cards


META = {"pseudonym": "P1", "segment": "bakers", "relationship": "stranger", "language": "en"}


def upload_bytes(
    client: TestClient,
    project: int,
    data: bytes,
    *,
    name: str = "upload.txt",
    consent: bool,
    known_terms: list[str] | None = None,
    **meta: str,
):
    form = {**META, **meta, "consent": "true" if consent else "false"}
    if known_terms:
        form["known_terms"] = known_terms  # type: ignore[assignment]
    return client.post(
        f"/api/projects/{project}/interviews", data=form, files={"file": (name, data)}
    )


def upload(client: TestClient, project: int, fixture: str, **kwargs):
    return upload_bytes(client, project, (FIXTURES / fixture).read_bytes(), name=fixture, **kwargs)


def wait_status(client: TestClient, interview_id: int, status: str, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        body = client.get(f"/api/interviews/{interview_id}").json()
        if body["status"] == status:
            return body
        assert time.monotonic() < deadline, f"status stayed {body['status']!r}: {body.get('error')}"
        time.sleep(0.02)
