"""Speaker labelling for transcripts whose speakers are unknown (spec 7.1 step 2).

Turns go to the `speaker_label` prompt in batches. Only each turn's idx and text are sent:
`raw_speaker` (which may hold a real name) and the times stay out of the prompt.

Audio transcripts arrive as one turn per Whisper segment. Merging them by time would glue an
interviewer's question to the answer that follows, so they are merged only after labelling, by
`merge_same_speaker`.
"""

from dataclasses import replace

from verbatim.domain import ParsedTurn, Speaker
from verbatim.llm.client import LlmClient
from verbatim.llm.schemas import SpeakerLabelOut

BATCH_SIZE = 40


def _label_batch(
    client: LlmClient,
    batch: list[ParsedTurn],
    interviewer_name: str | None,
    interview_id: int | None,
    privacy_mode: str | None,
) -> dict[int, Speaker]:
    reply = client.complete_json(
        "fast",
        "speaker_label",
        {
            "interviewer_name": interviewer_name or "unknown",
            "turns": "\n".join(f"[{turn.idx}] {turn.text}" for turn in batch),
        },
        SpeakerLabelOut,
        "interview",
        step="speaker_label",
        interview_id=interview_id,
        privacy_mode=privacy_mode,
    )
    assert isinstance(reply, SpeakerLabelOut)
    wanted = {turn.idx for turn in batch}
    labels: dict[int, Speaker] = {}
    for label in reply.labels:
        if label.idx in wanted:  # a hallucinated idx must not label some other batch's turn
            labels.setdefault(label.idx, label.speaker)
    return labels


def label_speakers(
    client: LlmClient,
    turns: list[ParsedTurn],
    *,
    interviewer_name: str | None = None,
    interview_id: int | None = None,
    privacy_mode: str | None = None,
) -> list[ParsedTurn]:
    """Return `turns` with interviewer / interviewee / unknown filled in by the `fast` model.

    Everything but the speaker is left as it was. A turn the model did not label keeps the
    speaker it had. `privacy_mode` is the project's per-call override (it only tightens).
    """
    labels: dict[int, Speaker] = {}
    for lo in range(0, len(turns), BATCH_SIZE):
        batch = turns[lo : lo + BATCH_SIZE]
        labels.update(_label_batch(client, batch, interviewer_name, interview_id, privacy_mode))
    return [replace(turn, speaker=labels.get(turn.idx, turn.speaker)) for turn in turns]


_MERGEABLE = (Speaker.INTERVIEWER, Speaker.INTERVIEWEE)


def merge_same_speaker(turns: list[ParsedTurn]) -> list[ParsedTurn]:
    """Join each run of consecutive turns by the same speaker into one turn; renumber from 0.

    Only interviewer and interviewee runs merge: an unknown speaker never does, since two
    unknown turns may be two different people. A change of speaker always starts a new turn.
    Text is joined with a space, the start is the first turn's and the end the last turn's.
    """
    merged: list[ParsedTurn] = []
    for turn in turns:
        previous = merged[-1] if merged else None
        if previous is not None and turn.speaker in _MERGEABLE and turn.speaker == previous.speaker:
            merged[-1] = replace(previous, end_s=turn.end_s, text=f"{previous.text} {turn.text}")
        else:
            merged.append(turn)
    return [replace(turn, idx=i) for i, turn in enumerate(merged)]
