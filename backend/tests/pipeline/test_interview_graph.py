"""The per-interview graph (Task 11b): order of steps, checkpoints, failures and persistence."""

from contextlib import contextmanager
from pathlib import Path

import pytest
from helpers import read
from pydantic import SecretStr
from sqlmodel import Session, select

from verbatim.domain import CardKind, Level, ParsedTurn, Speaker, Stance
from verbatim.evidence.extract import ExtractionResult, GroundedCard
from verbatim.ingest.audio import Chunk, TranscriptionUnavailable
from verbatim.llm.cache import Cache
from verbatim.llm.client import LlmClient, LlmOutputError, ProvidersExhausted
from verbatim.llm.runlog import RunLogger
from verbatim.llm.scheduler import NoopScheduler
from verbatim.models import EvidenceCard, Interview, PiiMap, RunLog, Turn
from verbatim.pipeline import interview_graph as ig
from verbatim.pipeline.interview_graph import RunContext, thread_id
from verbatim.pipeline.runner import (
    NO_CHECKPOINT,
    paused_turns,
    resume_interview,
    retry_interview,
    start_interview,
)
from verbatim.pipeline.service import (
    apply_speaker_answer,
    fail_interrupted,
    known_terms_for,
    merge_overlapping_cards,
    set_status,
    speaker_terms,
)

from .stubs import SECOND_MODEL, STRONG_MODEL, PipelineStub, fake_groq, make_interview, make_project

NAMED_VTT = """WEBVTT

1
00:00:01.000 --> 00:00:04.000
<v Rohan>Thanks Marie Dubois. When did you last run out of bread?</v>

2
00:00:05.000 --> 00:00:12.000
<v Marie>Last Sunday. I emailed marie.dubois@example.com to myself a reminder and Dubois family drove to the market.</v>
"""


def text_source(name: str) -> dict:
    return {"kind": "text", "fmt": name.rsplit(".", 1)[1], "text": read(name)}


def ctx_for(engine, settings, client, events=None, **kwargs) -> RunContext:
    sink = events if events is not None else []
    return RunContext(client=client, engine=engine, settings=settings, emit=sink.append, **kwargs)


def status_of(engine, interview_id: int) -> tuple[str, str | None]:
    with Session(engine) as session:
        interview = session.get(Interview, interview_id)
        assert interview is not None
        return interview.status, interview.error


def rows(engine, model, interview_id: int) -> list:
    with Session(engine) as session:
        return list(session.exec(select(model).where(model.interview_id == interview_id)).all())


@pytest.fixture
def project(engine) -> int:
    return make_project(engine)


@pytest.fixture
def interview(engine, project) -> int:
    return make_interview(engine, project)


# ------------------------------------------------------------------ the happy path


def test_labelled_vtt_runs_to_done_and_persists_pseudonymised(engine, settings, graph, interview):
    stub, events = PipelineStub(), []
    ctx = ctx_for(engine, settings, stub, events)
    status = start_interview(graph, ctx, interview, text_source("zoom.vtt"), ["Marie Dubois"])
    assert status == "done" and status_of(engine, interview) == ("done", None)
    # labelled with a known interviewer: no speaker labelling, straight to extraction
    assert stub.steps() == ["extract", "second_opinion"]
    turns = sorted(rows(engine, Turn, interview), key=lambda t: t.idx)
    assert [t.speaker for t in turns] == [
        "interviewer",
        "interviewee",
        "interviewer",
        "interviewee",
    ]
    cards = rows(engine, EvidenceCard, interview)
    assert cards and all(c.model == STRONG_MODEL and c.prompt_version for c in cards)
    for card in cards:  # every quote is a slice of its (interviewee) turn
        turn = next(t for t in turns if t.idx == card.turn_ids[0])
        assert turn.speaker == "interviewee"
        assert turn.text_pseudo[card.char_span[0] : card.char_span[1]] == card.quote
        assert card.hypothesis_id is not None and card.stance == "supports" and card.level == 4
    steps = [(e["step"], e["status"]) for e in events if e["step"] != "pipeline"]
    assert [s for s, st in steps if st == "complete"] == [
        "parse", "assign_roles", "pseudonymize", "save_turns", "extract", "second_opinion",
        "persist", "post_process_hooks",
    ]  # fmt: skip
    assert events[-1] == {"interview_id": interview, "step": "pipeline", "status": "done"}
    assert all(e["interview_id"] == interview for e in events)
    # the raw transcript does not linger in the checkpoint database once the interview is done
    assert graph.get_state({"configurable": {"thread_id": thread_id(interview)}}).values == {}


def test_models_only_ever_see_pseudonymised_text(engine, settings, graph, project):
    interview = make_interview(engine, project)
    stub = PipelineStub()
    source = {"kind": "text", "fmt": "vtt", "text": NAMED_VTT}
    terms = known_terms_for("marie dubois", None, ["Fournil Express"])
    assert (
        start_interview(graph, ctx_for(engine, settings, stub), interview, source, terms) == "done"
    )
    prompts = "\n".join(stub.all_prompt_text())
    for real in ("Marie", "Dubois", "marie.dubois@example.com", "Rohan"):
        assert real not in prompts
    with Session(engine) as session:
        originals = {r.original for r in session.exec(select(PiiMap)).all()}
    assert "Marie Dubois" in originals
    stored = " ".join(t.text_pseudo for t in rows(engine, Turn, interview))
    assert "Dubois" not in stored and "[NAME_1]" in stored


def test_unlabelled_transcript_is_pseudonymised_before_the_speaker_labeller(
    engine, settings, graph, project
):
    interview = make_interview(engine, project, source_type="txt")
    stub = PipelineStub()
    text = (
        "Hello Marie Dubois, how do you buy bread?\n\nI walk to the corner shop with Paul Martin."
    )
    source = {"kind": "text", "fmt": "txt", "text": text}
    status = start_interview(
        graph, ctx_for(engine, settings, stub), interview, source, ["Marie Dubois"]
    )
    assert status == "awaiting_speaker_check"
    assert stub.steps() == ["speaker_label"]
    label_prompt = stub.calls[0]["text"]
    assert "Marie" not in label_prompt and "Paul Martin" not in label_prompt
    assert "Rohan" not in label_prompt  # the interviewer's real name is not sent either


# ------------------------------------------------------------------ the speaker check


def test_unlabelled_interview_pauses_then_resumes_with_the_founders_fixes(
    engine, settings, graph, project
):
    interview = make_interview(engine, project, source_type="txt")
    stub, events = PipelineStub(), []
    ctx = ctx_for(engine, settings, stub, events)
    assert start_interview(graph, ctx, interview, text_source("wall.txt"), []) == (
        "awaiting_speaker_check"
    )
    assert status_of(engine, interview) == ("awaiting_speaker_check", None)
    assert events[-1]["status"] == "awaiting_speaker_check"
    guessed = paused_turns(graph, interview)
    assert guessed is not None and [t.speaker for t in guessed] == [Speaker.INTERVIEWEE] * 2
    assert rows(engine, Turn, interview) == []  # turns are saved only once speakers are final
    assert resume_interview(graph, ctx, interview, {"overrides": {"0": "interviewer"}}) == "done"
    turns = sorted(rows(engine, Turn, interview), key=lambda t: t.idx)
    assert [t.speaker for t in turns] == ["interviewer", "interviewee"]
    cards = rows(engine, EvidenceCard, interview)
    assert cards and all(c.turn_ids[0] == 1 for c in cards)  # never the interviewer's turn
    assert stub.steps().count("speaker_label") == 1  # resuming does not label again


def test_after_the_check_consecutive_same_speaker_turns_merge_and_cards_use_final_idx(
    engine, settings, graph, project
):
    interview = make_interview(engine, project, source_type="txt")
    ctx = ctx_for(engine, settings, PipelineStub())
    text = "How do you buy bread?\n\nAt the corner shop.\n\nEvery single morning before work."
    start_interview(graph, ctx, interview, {"kind": "text", "fmt": "txt", "text": text}, [])
    resume_interview(graph, ctx, interview, {"overrides": {"0": "interviewer"}})
    turns = sorted(rows(engine, Turn, interview), key=lambda t: t.idx)
    assert [(t.idx, t.speaker) for t in turns] == [(0, "interviewer"), (1, "interviewee")]
    assert turns[1].text_pseudo == "At the corner shop. Every single morning before work."
    assert {c.turn_ids[0] for c in rows(engine, EvidenceCard, interview)} == {1}


def test_apply_speaker_answer_names_then_overrides():
    turns = [
        ParsedTurn(0, Speaker.UNKNOWN, "Rohan", None, None, "Hi?"),
        ParsedTurn(1, Speaker.UNKNOWN, "Marie", None, None, "Hello."),
        ParsedTurn(2, Speaker.INTERVIEWEE, None, None, None, "Unnamed."),
        ParsedTurn(3, Speaker.UNKNOWN, "Marie", None, None, "Me again."),
    ]
    fixed = apply_speaker_answer(
        turns, {"interviewer_raw_speaker": "Rohan", "overrides": {"3": "unknown"}}
    )
    assert [t.speaker for t in fixed] == [
        Speaker.INTERVIEWER, Speaker.INTERVIEWEE, Speaker.INTERVIEWEE, Speaker.UNKNOWN,
    ]  # fmt: skip


# ------------------------------------------------------------------ failures and retry


def test_a_failed_step_marks_the_interview_failed_and_retry_resumes_from_the_checkpoint(
    engine, settings, graph, interview
):
    stub = PipelineStub(
        errors={"extract": [ProvidersExhausted("extract: all providers exhausted")]}
    )
    ctx = ctx_for(engine, settings, stub)
    assert start_interview(graph, ctx, interview, text_source("zoom.vtt"), []) == "failed"
    status, error = status_of(engine, interview)
    assert status == "failed" and error is not None
    assert error.startswith("extract:") and "all providers exhausted" in error
    assert rows(engine, EvidenceCard, interview) == []
    assert retry_interview(graph, ctx, interview) == "done"
    assert status_of(engine, interview) == ("done", None)
    assert stub.steps() == ["extract", "extract", "second_opinion"]  # nothing earlier re-ran
    assert rows(engine, EvidenceCard, interview)


def test_a_retry_without_a_checkpoint_stays_failed(engine, settings, graph, interview):
    stub = PipelineStub(
        errors={"extract": [ProvidersExhausted("extract: all providers exhausted")]}
    )
    ctx = ctx_for(engine, settings, stub)
    start_interview(graph, ctx, interview, text_source("zoom.vtt"), [])
    graph.checkpointer.delete_thread(thread_id(interview))  # the checkpoint database was reset
    assert retry_interview(graph, ctx, interview) == "failed"
    assert status_of(engine, interview) == ("failed", NO_CHECKPOINT)
    assert rows(engine, EvidenceCard, interview) == []


def test_an_empty_transcript_fails_at_parse(engine, settings, graph, interview):
    ctx = ctx_for(engine, settings, PipelineStub())
    empty = {"kind": "text", "fmt": "vtt", "text": "WEBVTT\n\n"}
    assert start_interview(graph, ctx, interview, empty, []) == "failed"
    assert status_of(engine, interview) == ("failed", "parse: Transcript is empty")


def test_starting_again_discards_a_stale_thread(engine, settings, graph, project):
    interview = make_interview(engine, project, source_type="txt")
    ctx = ctx_for(engine, settings, PipelineStub())
    start_interview(graph, ctx, interview, text_source("wall.txt"), [])
    assert paused_turns(graph, interview) is not None
    assert start_interview(graph, ctx, interview, text_source("zoom.vtt"), []) == "done"


# ------------------------------------------------------------------ post-process hooks


def test_hooks_run_in_order_after_persist(engine, settings, graph, interview, monkeypatch):
    seen: list[tuple[str, int, int]] = []

    def first(session: Session, interview_id: int) -> None:
        cards = session.exec(select(EvidenceCard).where(EvidenceCard.interview_id == interview_id))
        seen.append(("first", interview_id, len(cards.all())))

    def second(session: Session, interview_id: int) -> None:
        seen.append(("second", interview_id, 0))

    monkeypatch.setattr(ig, "POST_PROCESS_HOOKS", [first, second])
    start_interview(
        graph, ctx_for(engine, settings, PipelineStub()), interview, text_source("zoom.vtt"), []
    )
    assert [s[0] for s in seen] == ["first", "second"]
    assert seen[0][1] == interview and seen[0][2] > 0  # the cards were already persisted


def test_register_post_process_hook_adds_last_by_default_and_first_on_request():
    def one(session: Session, interview_id: int) -> None: ...

    def two(session: Session, interview_id: int) -> None: ...

    def three(session: Session, interview_id: int) -> None: ...

    ig.register_post_process_hook(one)
    ig.register_post_process_hook(two)
    ig.register_post_process_hook(three, first=True)
    assert ig.POST_PROCESS_HOOKS == [three, one, two]


def test_register_post_process_hook_replaces_a_hook_of_the_same_module_and_name(monkeypatch):
    def make(tag: str):
        def hook(session: Session, interview_id: int) -> None:
            pass

        hook.tag = tag  # type: ignore[attr-defined]
        return hook

    def other(session: Session, interview_id: int) -> None:
        pass

    old, new = make("old"), make("new")  # two function objects with one qualified name
    assert old.__qualname__ == new.__qualname__
    ig.register_post_process_hook(old)
    ig.register_post_process_hook(other)
    ig.register_post_process_hook(new)  # as after a module reload: moved, never duplicated
    assert ig.POST_PROCESS_HOOKS == [other, new]
    ig.register_post_process_hook(make("newer"), first=True)
    assert [h.tag for h in ig.POST_PROCESS_HOOKS if hasattr(h, "tag")] == ["newer"]
    assert ig.POST_PROCESS_HOOKS[1:] == [other]


def test_a_hook_exception_fails_the_interview_with_the_hook_name(
    engine, settings, graph, interview, monkeypatch
):
    calls: list[str] = []

    def lock_hypotheses(session: Session, interview_id: int) -> None:
        calls.append("lock")
        if len(calls) == 1:  # breaks once
            raise RuntimeError("database is locked")

    monkeypatch.setattr(ig, "POST_PROCESS_HOOKS", [lock_hypotheses])
    stub = PipelineStub()
    ctx = ctx_for(engine, settings, stub)
    assert start_interview(graph, ctx, interview, text_source("zoom.vtt"), []) == "failed"
    status, error = status_of(engine, interview)
    assert status == "failed" and "lock_hypotheses" in (error or "")
    llm_calls = len(stub.calls)
    assert retry_interview(graph, ctx, interview) == "done"
    assert calls == ["lock", "lock"] and len(stub.calls) == llm_calls


# ------------------------------------------------------------------ second opinion


def test_second_opinions_are_stored_with_their_grade(engine, settings, graph, interview):
    events: list[dict] = []
    start_interview(
        graph, ctx_for(engine, settings, PipelineStub(), events), interview,
        text_source("zoom.vtt"), [],
    )  # fmt: skip
    cards = rows(engine, EvidenceCard, interview)
    graded = [c for c in cards if c.second_opinion]
    assert graded  # one of the low-confidence cards (cap: 20%, rounded up)
    assert graded[0].second_opinion == {
        "model": SECOND_MODEL, "level": 4, "stance": "supports", "hypothesis_code": "H1",
        "agrees": True, "independent": True,
    }  # fmt: skip
    assert not graded[0].needs_eye
    done = next(e for e in events if e["step"] == "second_opinion" and e["status"] == "complete")
    assert done["detail"] == {"selected": len(graded), "forced_over_cap": 0, "failed": 0}


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (ProvidersExhausted("second_opinion: all providers exhausted"), "unavailable"),
        (LlmOutputError("second_opinion: output failed schema validation"), "invalid_output"),
    ],
)
def test_a_failed_second_opinion_degrades_per_card(
    engine, settings, graph, interview, error, reason
):
    stub = PipelineStub(errors={"second_opinion": [error]})
    events: list[dict] = []
    ctx = ctx_for(engine, settings, stub, events)
    assert start_interview(graph, ctx, interview, text_source("zoom.vtt"), []) == "done"
    failed = [c for c in rows(engine, EvidenceCard, interview) if c.second_opinion]
    assert len(failed) == 1
    assert failed[0].second_opinion == {"error": reason} and failed[0].needs_eye
    done = next(e for e in events if e["step"] == "second_opinion" and e["status"] == "complete")
    assert done["detail"]["failed"] == 1


# ------------------------------------------------------------------ privacy routing


def test_the_projects_privacy_mode_goes_with_every_llm_call(engine, settings, graph):
    project = make_project(engine, privacy_mode="sensitive")
    interview = make_interview(engine, project, source_type="txt")
    stub = PipelineStub()
    ctx = ctx_for(engine, settings, stub)
    start_interview(graph, ctx, interview, text_source("wall.txt"), [])
    resume_interview(graph, ctx, interview, {"overrides": {"0": "interviewer"}})
    assert {c["step"] for c in stub.calls} == {"speaker_label", "extract", "second_opinion"}
    assert {c["privacy_mode"] for c in stub.calls} == {"sensitive"}
    assert {c["content"] for c in stub.calls} == {"interview"}


# ------------------------------------------------------------------ audio


class FakeAudio:
    """Replaces re-encoding and transcription; records which engine ran with which mode."""

    def __init__(self, groq_fails: bool = False) -> None:
        self.groq_fails = groq_fails
        self.calls: list[tuple[str, str | None, str | None]] = []
        self.chunks_open = False

    @contextmanager
    def reencoded_chunks(self, src: Path):
        assert src.exists()
        self.chunks_open = True
        try:
            yield [Chunk(src, 0.0)]
        finally:
            self.chunks_open = False

    def transcribe(
        self, chunks, engine, language, *, settings, byo_groq_key=None, privacy_mode=None
    ):
        assert self.chunks_open  # transcription happens inside the context manager
        self.calls.append((engine, language, privacy_mode))
        if engine == "groq" and self.groq_fails:
            raise TranscriptionUnavailable("rate_limited")
        return [
            ParsedTurn(0, Speaker.UNKNOWN, None, 0.0, 2.0, "How do you buy bread?"),
            ParsedTurn(1, Speaker.UNKNOWN, None, 2.5, 6.0, "I walk to the corner shop."),
        ]


@pytest.fixture
def fake_audio(monkeypatch) -> FakeAudio:
    fake = FakeAudio()
    monkeypatch.setattr(ig, "reencoded_chunks", fake.reencoded_chunks)
    monkeypatch.setattr(ig, "transcribe", fake.transcribe)
    return fake


def audio_file(settings) -> Path:
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    path = settings.uploads_dir / "interview.mp3"
    path.write_bytes(b"fake audio")
    return path


def test_audio_falls_back_to_local_when_groq_cannot_transcribe(
    engine, settings, graph, project, fake_audio
):
    fake_audio.groq_fails = True
    keyed = settings.model_copy(update={"groq_api_key": SecretStr("gsk_operator")})
    interview = make_interview(engine, project, source_type="audio", language="fr")
    src = audio_file(keyed)
    ctx = ctx_for(engine, keyed, PipelineStub())
    status = start_interview(graph, ctx, interview, {"kind": "audio", "path": str(src)}, [])
    assert status == "awaiting_speaker_check"
    assert fake_audio.calls == [("groq", "fr", "standard"), ("local", "fr", "standard")]
    assert not src.exists()  # deleted after transcription (keep_audio is off)
    with Session(engine) as session:
        assert session.get(Interview, interview).audio_deleted_at is not None


def test_audio_stays_local_without_a_key_or_in_sensitive_mode(engine, settings, graph, fake_audio):
    keyed = settings.model_copy(update={"groq_api_key": SecretStr("gsk_operator")})
    for privacy, s in (("standard", settings), ("sensitive", keyed)):
        project = make_project(engine, privacy_mode=privacy)
        interview = make_interview(engine, project, source_type="audio")
        src = audio_file(s)
        start_interview(
            graph,
            ctx_for(engine, s, PipelineStub()),
            interview,
            {"kind": "audio", "path": str(src)},
            [],
        )
    assert [c[0] for c in fake_audio.calls] == ["local", "local"]
    assert fake_audio.calls[1][2] == "sensitive"


def test_audio_is_kept_when_asked(engine, settings, graph, project, fake_audio):
    keep = settings.model_copy(update={"keep_audio": True})
    interview = make_interview(engine, project, source_type="audio")
    src = audio_file(keep)
    start_interview(
        graph,
        ctx_for(engine, keep, PipelineStub()),
        interview,
        {"kind": "audio", "path": str(src)},
        [],
    )
    assert src.exists()
    with Session(engine) as session:
        assert session.get(Interview, interview).audio_deleted_at is None


# ------------------------------------------------------------------ the real client


def real_llm(engine, settings, requests: list) -> LlmClient:
    keyed = settings.model_copy(update={"groq_api_key": SecretStr("gsk_fake")})
    return LlmClient(
        keyed,
        NoopScheduler(),
        Cache(engine),
        RunLogger(engine),
        http_client_factory=fake_groq(requests),
    )


def test_run_log_rows_carry_project_and_interview_and_reruns_cost_zero_tokens(
    engine, settings, graph
):
    requests: list = []
    first_project, second_project = make_project(engine), make_project(engine)
    first = make_interview(engine, first_project)
    second = make_interview(engine, second_project)
    for interview in (first, second):
        ctx = ctx_for(engine, settings, real_llm(engine, settings, requests))
        assert start_interview(graph, ctx, interview, text_source("zoom.vtt"), []) == "done"
    with Session(engine) as session:
        logs = session.exec(select(RunLog)).all()
    first_logs = [r for r in logs if r.interview_id == first]
    second_logs = [r for r in logs if r.interview_id == second]
    assert first_logs and {r.project_id for r in first_logs} == {first_project}
    assert {r.project_id for r in second_logs} == {second_project}
    assert not any(r.cache_hit for r in first_logs)
    # the same transcript again: every step is a cache hit and no request reaches the provider
    assert len(second_logs) == len(first_logs)
    assert all(r.cache_hit and r.tokens_in == r.tokens_out == 0 for r in second_logs)
    assert len(requests) == len(first_logs)
    cards = rows(engine, EvidenceCard, first)
    assert cards and {c.model for c in cards} == {"openai/gpt-oss-120b"}


# ------------------------------------------------------------------ card merge


def card(
    start: int,
    end: int,
    *,
    level=4,
    conf=0.8,
    stance=Stance.SUPPORTS,
    turn=1,
    kinds=("behaviour",),
    code="H1",
):
    text = TURN_TEXT[start:end]
    return GroundedCard(
        quote=text, llm_quote=text, turn_ids=(turn,), turn_idx=turn, char_start=start,
        char_end=end, grounding_method="exact", hypothesis_code=code, stance=stance,
        level=Level(level), kinds=tuple(CardKind(k) for k in kinds), rationale=f"r{level}{conf}",
        confidence=conf, model="m", prompt_version="v",
    )  # fmt: skip


TURN_TEXT = "I paid eight euros for a loaf there. Honestly, never again, I drove home."
TURNS = [ParsedTurn(1, Speaker.INTERVIEWEE, None, None, None, TURN_TEXT)]


def test_overlapping_cards_with_the_same_claim_merge_into_the_strongest():
    a = card(0, 36, level=5, kinds=("money",))
    b = card(25, 58, level=3, kinds=("behaviour", "money"))
    merged = merge_overlapping_cards([a, b], TURNS)
    assert len(merged) == 1
    m = merged[0]
    assert (m.level, m.rationale) == (Level.L5, a.rationale)
    assert (m.char_start, m.char_end) == (0, 58) and m.quote == TURN_TEXT[0:58]
    assert m.kinds == (CardKind.MONEY, CardKind.BEHAVIOUR)


def test_a_level_tie_keeps_the_more_confident_card():
    low, high = card(0, 20, conf=0.4), card(10, 36, conf=0.9)
    assert merge_overlapping_cards([low, high], TURNS)[0].rationale == high.rationale


def test_overlap_chains_merge_transitively():
    merged = merge_overlapping_cards([card(0, 20), card(15, 40), card(35, 58)], TURNS)
    assert [(m.char_start, m.char_end) for m in merged] == [(0, 58)]


@pytest.mark.parametrize(
    "other",
    [
        {"stance": Stance.CONTRADICTS},
        {"code": "H2"},
        {"code": None},
    ],
)
def test_cards_with_another_claim_never_merge(other):
    merged = merge_overlapping_cards([card(0, 36), card(10, 40, **other)], TURNS)
    assert len(merged) == 2


def test_touching_or_separate_spans_do_not_merge():
    assert len(merge_overlapping_cards([card(0, 20), card(20, 36)], TURNS)) == 2


def test_known_terms_capitalise_name_and_company_and_keep_the_founders_list():
    assert known_terms_for("marie dubois", "boulangerie mcDonald", ["la mie", " "]) == [
        "Marie Dubois", "Boulangerie McDonald", "la mie",
    ]  # fmt: skip
    assert known_terms_for(None, "  ", None) == []


# ------------------------------------------------------------------ Task 11b review fixes


def test_a_turn_left_unknown_after_the_check_is_never_cited(engine, settings, graph, project):
    interview = make_interview(engine, project, source_type="txt")
    ctx = ctx_for(engine, settings, PipelineStub())
    text = (
        "How do you buy bread?\n\n"
        "Hmm I paid eight euros for a loaf at the market last Sunday.\n\n"
        "I walk to the corner shop every morning."
    )
    start_interview(graph, ctx, interview, {"kind": "text", "fmt": "txt", "text": text}, [])
    assert [t.speaker for t in paused_turns(graph, interview)] == [
        Speaker.INTERVIEWER, Speaker.UNKNOWN, Speaker.INTERVIEWEE,
    ]  # fmt: skip
    assert resume_interview(graph, ctx, interview, {"overrides": {}}) == "done"
    turns = {t.idx: t for t in rows(engine, Turn, interview)}
    unknown = {i for i, t in turns.items() if t.speaker == "unknown"}
    assert unknown  # the founder left it unresolved
    cards = rows(engine, EvidenceCard, interview)
    assert cards and all(turns[c.turn_ids[0]].speaker == "interviewee" for c in cards)
    assert not any(set(c.turn_ids) & unknown for c in cards)


def test_speaker_label_names_are_pseudonymised_too(engine, settings, graph, project):
    interview = make_interview(engine, project)
    stub = PipelineStub()
    vtt = (
        "WEBVTT\n\n1\n00:00:01.000 --> 00:00:04.000\n"
        "<v Rohan>Thanks bea, how do you buy bread?</v>\n\n"
        "2\n00:00:05.000 --> 00:00:09.000\n"
        "<v bea>I walk to the corner shop, rohan, every morning.</v>\n"
    )
    source = {"kind": "text", "fmt": "vtt", "text": vtt}
    assert start_interview(graph, ctx_for(engine, settings, stub), interview, source, []) == "done"
    words = set("\n".join(stub.all_prompt_text()).casefold().replace(",", " ").split())
    assert "bea" not in words and "rohan" not in words
    with Session(engine) as session:
        originals = {r.original for r in session.exec(select(PiiMap)).all()}
    assert {"Bea", "Rohan"} <= originals  # title-cased like the interviewee name


def test_generic_speaker_labels_are_not_redaction_terms():
    raw = [
        "marie dubois",
        "Speaker 1",
        "SPEAKER B",
        "Interviewer",
        "Participant 2",
        None,
        "Marie Dubois",
    ]
    assert speaker_terms(raw) == ["Marie Dubois"]


def card_on_turn3(quote: str, stance: Stance, *, conf: float) -> GroundedCard:
    text = "I paid eight euros for a loaf there. Honestly, never again."
    start = text.index(quote)
    return GroundedCard(
        quote=quote, llm_quote=quote, turn_ids=(3,), turn_idx=3, char_start=start,
        char_end=start + len(quote), grounding_method="exact", hypothesis_code="H1",
        stance=stance, level=Level.L4, kinds=(CardKind.MONEY,), rationale="r",
        confidence=conf, model=STRONG_MODEL, prompt_version="v",
    )  # fmt: skip


def test_a_span_shared_by_two_claims_keeps_each_cards_own_grade(
    engine, settings, graph, interview, monkeypatch
):
    quote = "I paid eight euros for a loaf there"
    sure = card_on_turn3(quote, Stance.CONTRADICTS, conf=0.9)  # not selected for a second opinion
    unsure = card_on_turn3(quote, Stance.SUPPORTS, conf=0.5)  # same span, selected
    monkeypatch.setattr(ig, "extract_cards", lambda *a, **k: ExtractionResult(cards=[sure, unsure]))
    disagree = {"hypothesis": "H1", "stance": "supports", "level": 2, "confidence": 0.9}
    ctx = ctx_for(engine, settings, PipelineStub(second_reply=disagree))
    assert start_interview(graph, ctx, interview, text_source("zoom.vtt"), []) == "done"
    by_stance = {c.stance: c for c in rows(engine, EvidenceCard, interview)}
    assert by_stance["supports"].second_opinion["level"] == 2 and by_stance["supports"].needs_eye
    assert by_stance["contradicts"].second_opinion is None
    assert not by_stance["contradicts"].needs_eye


def test_startup_sweep_fails_interviews_left_processing(engine, settings, graph, interview):
    stub = PipelineStub(
        errors={"extract": [ProvidersExhausted("extract: all providers exhausted")]}
    )
    ctx = ctx_for(engine, settings, stub)
    start_interview(graph, ctx, interview, text_source("zoom.vtt"), [])
    set_status(engine, interview, "processing")  # as if the process stopped mid-run
    done = make_interview(engine, make_project(engine), status="done")
    assert fail_interrupted(engine) == 1
    assert status_of(engine, interview) == ("failed", "interrupted")
    assert status_of(engine, done) == ("done", None)
    assert retry_interview(graph, ctx, interview) == "done"  # resumes from its checkpoint


def test_q_a_labels_are_not_redaction_terms(engine, settings, graph, project):
    assert speaker_terms(["Q", "A", "I", "R", " a "]) == []
    interview = make_interview(engine, project, source_type="txt")
    text = "Q: Did I ask a question?\nA: I paid a lot for a loaf. I think a lot."
    source = {"kind": "text", "fmt": "txt", "text": text}
    start_interview(graph, ctx_for(engine, settings, PipelineStub()), interview, source, [])
    words = " ".join(t.text for t in paused_turns(graph, interview)).split()
    assert words.count("a") == 4 and words.count("I") == 3
    assert not any(w.startswith("[NAME_") for w in words)


def test_role_labels_skipped():
    roles = ["Moderator", "S1", "P1", "R2", "Researcher", "host 2", "Guest", "Respondent",
             "Customer", "Client B", "User", "Founder", "Int", "Resp", "INT 1", "Speaker 10"]  # fmt: skip
    assert speaker_terms(roles) == []


def test_a_real_two_word_name_label_is_still_redacted():
    assert speaker_terms(["Moderator", "jean dupont", "Al"]) == ["Jean Dupont"]  # "Al": too short


def test_names_that_start_like_a_role_are_still_names():
    assert speaker_terms(["Intan", "Hostin", "Int1", "Host B"]) == ["Intan", "Hostin"]
