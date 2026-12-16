import pytest
from evidence.stubs import StubClient, real_client
from helpers import pt

from verbatim.domain import ParsedTurn, Speaker
from verbatim.ingest.audio import segments_to_turns
from verbatim.ingest.speakers import BATCH_SIZE, label_speakers, merge_same_speaker
from verbatim.llm.schemas import SpeakerLabelOut


def seg(start: float, end: float, text: str) -> dict:
    return {"start": start, "end": end, "text": text}


def out(*pairs: tuple[int, str]) -> SpeakerLabelOut:
    """A model reply labelling each (idx, speaker) pair."""
    return SpeakerLabelOut.model_validate(
        {"labels": [{"idx": i, "speaker": s, "confidence": 0.9} for i, s in pairs]}
    )


def stub_labels(speakers: list[str], start: int = 0) -> StubClient:
    return StubClient(replies=[out(*((start + n, s) for n, s in enumerate(speakers)))])


def test_label_speakers_applies_labels():
    out_turns = label_speakers(
        stub_labels(["interviewer", "interviewee"]), [pt(0, "unknown", "Q?"), pt(1, "unknown", "A.")]
    )
    assert [t.speaker for t in out_turns] == [Speaker.INTERVIEWER, Speaker.INTERVIEWEE]


def test_turns_keep_idx_text_times_and_raw_speaker():
    turns = [
        ParsedTurn(3, Speaker.UNKNOWN, "Speaker 1", 1.5, 4.0, "How do you buy bread?"),
        ParsedTurn(4, Speaker.UNKNOWN, None, 4.5, 9.0, "At the corner shop."),
    ]
    result = label_speakers(stub_labels(["interviewer", "interviewee"], start=3), turns)
    for before, after in zip(turns, result, strict=True):
        assert (after.idx, after.text, after.start_s, after.end_s, after.raw_speaker) == (
            before.idx,
            before.text,
            before.start_s,
            before.end_s,
            before.raw_speaker,
        )
    assert [t.speaker for t in result] == [Speaker.INTERVIEWER, Speaker.INTERVIEWEE]


def test_the_prompt_gets_turn_idx_and_text_only():
    client = stub_labels(["interviewer"])
    turn = ParsedTurn(0, Speaker.UNKNOWN, "Marie Dupont", 0.0, 1.0, "Hello, how are you?")
    label_speakers(client, [turn], interview_id=7)
    call = client.calls[0]
    assert call["variables"]["turns"] == "[0] Hello, how are you?"
    assert "Marie Dupont" not in call["rendered"]
    assert (call["role"], call["prompt_id"], call["content"], call["step"]) == (
        "fast",
        "speaker_label",
        "interview",
        "speaker_label",
    )
    assert call["schema"] is SpeakerLabelOut and call["interview_id"] == 7


def test_interviewer_name_is_passed_when_known_and_unknown_otherwise():
    client = stub_labels(["interviewer"])
    label_speakers(client, [pt(0, "unknown", "Hi")])
    assert client.last_variables["interviewer_name"] == "unknown"
    label_speakers(client, [pt(0, "unknown", "Hi")], interviewer_name="Rohan")
    assert client.last_variables["interviewer_name"] == "Rohan"


def test_turns_go_in_batches_of_forty():
    assert BATCH_SIZE == 40
    turns = [pt(i, "unknown", f"turn {i}") for i in range(85)]
    replies = [
        out(*((i, "interviewer" if i % 2 == 0 else "interviewee") for i in range(lo, hi)))
        for lo, hi in [(0, 40), (40, 80), (80, 85)]
    ]
    client = StubClient(replies=replies)
    result = label_speakers(client, turns)
    assert len(client.calls) == 3
    sizes = [c["variables"]["turns"].count("\n") + 1 for c in client.calls]
    assert sizes == [40, 40, 5]
    assert client.calls[1]["variables"]["turns"].startswith("[40] turn 40")
    assert [t.idx for t in result] == list(range(85))
    assert [t.speaker for t in result] == [
        Speaker.INTERVIEWER if i % 2 == 0 else Speaker.INTERVIEWEE for i in range(85)
    ]


def test_any_other_label_becomes_unknown():
    reply = out((0, "interviewer"), (1, "narrator"), (2, "Speaker A"), (3, ""))
    turns = [pt(i, "unknown", f"t{i}") for i in range(4)]
    result = label_speakers(StubClient(replies=[reply]), turns)
    assert [t.speaker for t in result] == [
        Speaker.INTERVIEWER,
        Speaker.UNKNOWN,
        Speaker.UNKNOWN,
        Speaker.UNKNOWN,
    ]


def test_label_case_and_padding_are_forgiven():
    reply = out((0, " Interviewer "), (1, "INTERVIEWEE"))
    result = label_speakers(
        StubClient(replies=[reply]), [pt(0, "unknown", "Q?"), pt(1, "unknown", "A.")]
    )
    assert [t.speaker for t in result] == [Speaker.INTERVIEWER, Speaker.INTERVIEWEE]


def test_a_turn_the_model_skipped_keeps_its_speaker_and_an_idx_in_no_turn_is_ignored():
    reply = out((0, "interviewer"), (99, "interviewee"))
    turns = [pt(0, "unknown", "Q?"), pt(1, "unknown", "A.")]
    result = label_speakers(StubClient(replies=[reply]), turns)
    assert [t.speaker for t in result] == [Speaker.INTERVIEWER, Speaker.UNKNOWN]


def test_reply_labelling_another_batchs_turn_is_ignored():
    turns = [pt(i, "unknown", f"turn {i}") for i in range(50)]
    first = out(*[(i, "interviewer") for i in range(40)], (45, "interviewee"))  # 45 is in batch 2
    second = out(*[(i, "interviewer") for i in range(40, 50) if i != 45])  # and is skipped there
    result = label_speakers(StubClient(replies=[first, second]), turns)
    assert result[45].speaker is Speaker.UNKNOWN
    assert all(t.speaker is Speaker.INTERVIEWER for t in result if t.idx != 45)


def test_no_turns_means_no_call():
    client = StubClient(replies=[out()])
    assert label_speakers(client, []) == []
    assert client.calls == []


def test_confidence_is_clamped_and_optional_in_the_schema():
    parsed = SpeakerLabelOut.model_validate(
        {"labels": [{"idx": 0, "speaker": "interviewer", "confidence": 7}, {"idx": 1, "speaker": "x"}]}
    )
    assert [label.confidence for label in parsed.labels] == [1.0, 0.0]
    assert [label.speaker for label in parsed.labels] == [Speaker.INTERVIEWER, Speaker.UNKNOWN]


def test_end_to_end_through_the_real_client_and_prompt(tmp_path):
    reply = {
        "labels": [
            {"idx": 0, "speaker": "interviewer", "confidence": 0.95},
            {"idx": 1, "speaker": "interviewee", "confidence": 0.9},
        ]
    }
    client, requests = real_client(tmp_path, reply)
    result = label_speakers(client, [pt(0, "unknown", "Q?"), pt(1, "unknown", "A.")])
    assert [t.speaker for t in result] == [Speaker.INTERVIEWER, Speaker.INTERVIEWEE]
    assert len(requests) == 1


@pytest.mark.parametrize("n", [1, 40, 41])
def test_batch_boundaries_never_drop_a_turn(n):
    turns = [pt(i, "unknown", f"t{i}") for i in range(n)]
    batches = [range(lo, min(lo + 40, n)) for lo in range(0, n, 40)]
    client = StubClient(replies=[out(*((i, "interviewee") for i in b)) for b in batches])
    result = label_speakers(client, turns)
    assert len(result) == n and all(t.speaker is Speaker.INTERVIEWEE for t in result)


def spoken(idx: int, speaker: str, text: str, start: float, end: float) -> ParsedTurn:
    return ParsedTurn(idx, Speaker(speaker), None, start, end, text)


def test_merge_same_speaker_joins_runs():
    turns = [
        spoken(0, "interviewer", "How do you buy bread?", 0, 2),
        spoken(1, "interviewer", "Every day?", 2, 3),
        spoken(2, "interviewee", "At the corner shop.", 3, 5),
        spoken(3, "interviewee", "Mostly.", 5, 6),
        spoken(4, "interviewee", "Sometimes the market.", 6, 8),
    ]
    merged = merge_same_speaker(turns)
    assert [(t.idx, t.speaker, t.start_s, t.end_s, t.text) for t in merged] == [
        (0, Speaker.INTERVIEWER, 0, 3, "How do you buy bread? Every day?"),
        (1, Speaker.INTERVIEWEE, 3, 8, "At the corner shop. Mostly. Sometimes the market."),
    ]


def test_unknown_never_merges():
    turns = [
        spoken(0, "unknown", "one", 0, 1),
        spoken(1, "unknown", "two", 1, 2),
        spoken(2, "interviewee", "three", 2, 3),
        spoken(3, "unknown", "four", 3, 4),
        spoken(4, "unknown", "five", 4, 5),
    ]
    merged = merge_same_speaker(turns)
    assert [(t.idx, t.text) for t in merged] == [
        (0, "one"),
        (1, "two"),
        (2, "three"),
        (3, "four"),
        (4, "five"),
    ]


def test_merge_never_crosses_speaker_change():
    turns = [
        spoken(0, "interviewee", "a", 0, 1),
        spoken(1, "interviewer", "b", 1, 2),
        spoken(2, "interviewee", "c", 2, 3),
        spoken(3, "unknown", "d", 3, 4),
        spoken(4, "interviewee", "e", 4, 5),
    ]
    merged = merge_same_speaker(turns)
    assert [(t.speaker, t.text) for t in merged] == [(t.speaker, t.text) for t in turns]
    assert [t.idx for t in merged] == [0, 1, 2, 3, 4]


def test_merge_same_speaker_renumbers_and_handles_empty():
    assert merge_same_speaker([]) == []
    turns = [spoken(7, "interviewee", "x", 0, 1), spoken(9, "interviewee", "y", 1, 2)]
    assert [(t.idx, t.text) for t in merge_same_speaker(turns)] == [(0, "x y")]
    assert [t.idx for t in turns] == [7, 9]  # the input is not mutated


def test_question_and_answer_stay_apart_from_transcription_to_merge():
    # End to end for the evidence rule: contiguous Whisper segments, labelled, then merged.
    turns = segments_to_turns(
        [seg(0, 2, "Do you pay for it?"), seg(2, 4, "No, never."), seg(4, 5, "I use a spreadsheet.")],
        offset_s=0,
    )
    labelled = label_speakers(stub_labels(["interviewer", "interviewee", "interviewee"]), turns)
    merged = merge_same_speaker(labelled)
    assert [(t.speaker, t.text) for t in merged] == [
        (Speaker.INTERVIEWER, "Do you pay for it?"),
        (Speaker.INTERVIEWEE, "No, never. I use a spreadsheet."),
    ]
