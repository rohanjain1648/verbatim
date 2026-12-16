"""Fixtures for the coaching tests: a throwaway database and a few ready interviews."""

from collections.abc import Iterator

import pytest
from helpers import pt
from sqlalchemy import Engine
from sqlmodel import Session

from verbatim.db import init_db, make_engine

from .stubs import make_interview_with_turns


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_engine(tmp_path / "coaching.db")
    init_db(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine) -> Iterator[Session]:
    with Session(engine) as s:
        yield s


@pytest.fixture
def interview_low_ratio(engine) -> int:
    """The interviewer says 7 of 32 words (22%): under the 30% warning."""
    return make_interview_with_turns(
        engine,
        [
            pt(0, "interviewer", "Tell me about Monday."),
            pt(1, "interviewee", "Monday is the day we bake the most bread for the whole street."),
            pt(2, "interviewer", "Why that day?"),
            pt(3, "interviewee", "The market is open and everybody comes by early to buy some."),
        ],
    )  # fmt: skip
