import pytest
from helpers import read

from verbatim.domain import Speaker
from verbatim.ingest.transcript_parsers import (
    EmptyTranscriptError,
    assign_roles,
    parse_transcript,
)


def test_vtt_voice_tags_merge_consecutive_cues():
    turns = parse_transcript(read("zoom.vtt"), "vtt")
    assert [t.raw_speaker for t in turns[:3]] == ["Rohan", "Marie", "Rohan"]
    assert turns[1].start_s == 12.5 and "baguettes" in turns[1].text


def test_vtt_merges_text_times_and_strips_markup():
    turns = parse_transcript(read("zoom.vtt"), "vtt")
    assert [t.idx for t in turns] == [0, 1, 2, 3]
    assert turns[0].start_s == 1.0 and turns[0].end_s == 5.0
    assert turns[1].end_s == 20.25
    assert turns[1].text == (
        "Well, I usually walk to the corner shop for baguettes, "
        "but last Sunday it was closed so I drove to the market instead."
    )
    assert turns[3].text == "I paid eight euros for a loaf there. Honestly, never again."
    for t in turns:
        assert "<" not in t.text and "WEBVTT" not in t.text and "NOTE" not in t.text


def test_srt_name_prefix_merges_consecutive_cues():
    turns = parse_transcript(read("meet.srt"), "srt")
    assert [t.raw_speaker for t in turns] == ["Rohan", "Marie", "Rohan"]
    assert [t.idx for t in turns] == [0, 1, 2]
    assert turns[1].start_s == 7.0 and turns[1].end_s == 15.75
    assert turns[1].text == "I keep a spreadsheet, and I chase late payers by email every Friday."
    assert turns[2].start_s == 62.0


def test_txt_labelled_lines_have_no_timestamps():
    turns = parse_transcript(read("labelled.txt"), "txt")
    assert [t.raw_speaker for t in turns] == ["Rohan", "Marie", "Rohan", "Marie"]
    assert all(t.start_s is None and t.end_s is None for t in turns)
    assert turns[0].text == "Tell me about the last time you booked a venue."


def test_wall_paragraphs_are_separate_unlabelled_turns():
    turns = parse_transcript(read("wall.txt"), "txt")
    assert len(turns) == 2
    assert all(t.raw_speaker is None for t in turns)


def test_assign_roles_with_interviewer_name():
    turns, needs_check = assign_roles(parse_transcript(read("labelled.txt"), "txt"), "rohan")
    assert not needs_check and turns[0].speaker is Speaker.INTERVIEWER and turns[1].speaker is Speaker.INTERVIEWEE


def test_assign_roles_without_name_or_match_is_unknown():
    parsed = parse_transcript(read("labelled.txt"), "txt")
    for name in (None, "Someone Else"):
        turns, needs_check = assign_roles(parsed, name)
        assert needs_check and all(t.speaker is Speaker.UNKNOWN for t in turns)


def test_paste_without_labels_is_unknown_speaker():
    turns, needs_check = assign_roles(parse_transcript(read("wall.txt"), "txt"), "rohan")
    assert needs_check and all(t.speaker is Speaker.UNKNOWN for t in turns)


def test_empty_raises():
    with pytest.raises(EmptyTranscriptError, match="Transcript is empty"):
        parse_transcript("  \n ", "txt")
    assert issubclass(EmptyTranscriptError, ValueError)


def test_multi_voice_cue_splits_speakers():
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:05.000\n"
        "<v Marie>I paid 200.</v>\n<v Rohan>Would you pay 500?</v>\n\n"
        "00:00:06.000 --> 00:00:08.000\n"
        "<v Marie>No.</v>\n"
    )
    turns, needs_check = assign_roles(parse_transcript(vtt, "vtt"), "Rohan")
    assert [(t.raw_speaker, t.text) for t in turns] == [
        ("Marie", "I paid 200."),
        ("Rohan", "Would you pay 500?"),
        ("Marie", "No."),
    ]
    assert turns[0].start_s == turns[1].start_s == 1.0 and turns[1].end_s == 5.0
    assert not needs_check
    assert [t.speaker for t in turns] == [
        Speaker.INTERVIEWEE,
        Speaker.INTERVIEWER,
        Speaker.INTERVIEWEE,
    ]


def test_unrecognised_label_line_never_folds_into_previous_speaker():
    text = "Marie: I paid 200 euros.\nRohan (host): Would you pay 500?\nMarie: No."
    turns, needs_check = assign_roles(parse_transcript(text, "txt"), "Rohan")
    assert needs_check
    assert all(t.speaker is Speaker.UNKNOWN for t in turns)
    marie = [t for t in turns if t.raw_speaker == "Marie"]
    assert marie and all("Would you pay 500?" not in t.text for t in marie)
    assert any("Would you pay 500?" in t.text and t.raw_speaker is None for t in turns)
    stamped = parse_transcript("Marie: Yes.\n[00:01] Rohan: Really?", "txt")
    assert "Really?" not in stamped[0].text
