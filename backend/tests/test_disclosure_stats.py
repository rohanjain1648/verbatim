"""Disclosure stats table from RunLog (Task 32)."""

import sys
from pathlib import Path

import pytest
from sqlmodel import Session

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.disclosure_stats import disclosure_stats

from verbatim.db import init_db, make_engine
from verbatim.models import RunLog


@pytest.fixture
def seeded_db(tmp_path):
    db_file = tmp_path / "seed.db"
    eng = make_engine(db_file)
    init_db(eng)
    with Session(eng) as s:
        s.add(
            RunLog(
                step="extract",
                provider="groq",
                model="llama-3.3-70b-versatile",
                prompt_version="1",
                tokens_in=2000,
                tokens_out=400,
                interview_id=1,
            )
        )
        s.commit()
    eng.dispose()
    return db_file


def test_disclosure_stats_table(tmp_path, seeded_db):
    out = disclosure_stats(seeded_db)
    assert "| groq |" in out and "free tier" in out and "tokens" in out
