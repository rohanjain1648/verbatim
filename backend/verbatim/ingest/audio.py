"""Audio ingest: ffmpeg re-encode, Whisper transcription (Groq or local), audio deletion.

Flow (the caller, Task 11, composes it)::

    with reencoded_chunks(src) as chunks:          # 16 kHz mono mp3, 20-minute chunks, temp dir
        turns = transcribe(chunks, "groq", language)
    finalize_audio(src, keep_audio)                 # only after success; returns the deletion time

Audio is interview content, so the Groq engine obeys the same privacy rule as the LLM client:
it runs only where `allowed_chain` lets interview content go to Groq (never in sensitive mode
without confirmed zero retention) and it talks to Groq's endpoint and nowhere else. The local
engine never leaves the machine.
"""

import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import httpx
import openai

from verbatim.config import Settings, get_settings
from verbatim.domain import ParsedTurn, Speaker
from verbatim.llm.client import (
    UNUSABLE_STATUS,
    LlmUnavailableError,
    PrivacyViolation,
    effective_privacy_mode,
)
from verbatim.llm.providers import REGISTRY, allowed_chain

CHUNK_SECONDS = 1200  # 20 min at 32 kb/s is about 4.8 MB, well under Groq's free-tier upload cap
GROQ_WHISPER_MODEL = "whisper-large-v3-turbo"
_GROQ_TIMEOUT_S = 300.0  # an upload plus transcription of one chunk
_STDERR_TAIL_CHARS = 800
# The mp3 encoder's padding can leave a one-frame sliver after the last full chunk. At 32 kb/s
# (4 KB per second) anything under 1 KB is a fraction of a second: not worth a Whisper request.
_MIN_TAIL_BYTES = 1024

Engine = Literal["groq", "local"]
# A transcriber turns one audio file and a language ("fr", or None for automatic detection) into
# Whisper segments: dicts or objects with start, end (seconds) and text.
Transcriber = Callable[[Path, str | None], Sequence[Any]]

INSTALL_HINT = (
    "ffmpeg is not installed or not on PATH. Install it (Windows: `winget install Gyan.FFmpeg`, "
    "macOS: `brew install ffmpeg`, Debian/Ubuntu: `sudo apt install ffmpeg`) and restart."
)


class FfmpegMissing(RuntimeError):
    """ffmpeg is not installed, so audio cannot be re-encoded."""


class FfmpegError(RuntimeError):
    """ffmpeg ran and failed. The message is the tail of its stderr."""


class TranscriptionUnavailable(LlmUnavailableError):
    """Groq could not transcribe a chunk, so the pipeline may fall back to the local engine.

    `reason` is a fixed-vocabulary string and the message holds nothing else: no request or
    response object, header or key, and no chained cause (those carry the Authorization header).
    """

    def __init__(self, reason: str) -> None:
        super().__init__(f"Groq transcription unavailable ({reason})")
        self.reason = reason


@dataclass(frozen=True)
class Chunk:
    path: Path
    offset_s: float  # where this chunk starts in the original recording


# ---------------------------------------------------------------- ffmpeg re-encode


def reencode(src: Path, dst_dir: Path, *, chunk_seconds: int = CHUNK_SECONDS) -> list[Chunk]:
    """Re-encode `src` to 16 kHz mono 32 kb/s mp3, cut into `chunk_seconds` pieces in `dst_dir`.

    Chunk i starts at `i * chunk_seconds`; the segmenter cuts on mp3 frame boundaries, so the
    true start can be a few tens of milliseconds later.
    """
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise FfmpegMissing(INSTALL_HINT)
    dst_dir.mkdir(parents=True, exist_ok=True)
    for stale in dst_dir.glob("chunk_*.mp3"):  # a reused folder must not leak old chunks in
        stale.unlink()
    command = [
        ffmpeg, "-nostdin", "-y", "-v", "error",
        "-i", str(src),
        "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", "-c:a", "libmp3lame",
        "-f", "segment", "-segment_time", str(chunk_seconds), "-reset_timestamps", "1",
        str(dst_dir / "chunk_%04d.mp3"),
    ]  # fmt: skip
    done = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, check=False)
    if done.returncode != 0:
        stderr = done.stderr.decode("utf-8", errors="replace").strip()
        raise FfmpegError(stderr[-_STDERR_TAIL_CHARS:] or f"ffmpeg exited with {done.returncode}")
    paths = sorted(dst_dir.glob("chunk_*.mp3"))
    for tail in [p for p in paths[1:] if p.stat().st_size < _MIN_TAIL_BYTES]:
        tail.unlink()
        paths.remove(tail)
    if not paths:
        raise FfmpegError("ffmpeg produced no audio (does the file have an audio track?)")
    return [Chunk(path, float(i * chunk_seconds)) for i, path in enumerate(paths)]


@contextmanager
def reencoded_chunks(src: Path, *, chunk_seconds: int = CHUNK_SECONDS) -> Iterator[list[Chunk]]:
    """`reencode` into a temp folder that is always removed, also when the body raises."""
    with tempfile.TemporaryDirectory(prefix="verbatim-audio-") as folder:
        yield reencode(src, Path(folder), chunk_seconds=chunk_seconds)


# ---------------------------------------------------------------- segments to turns


def _field(segment: Any, name: str) -> Any:
    return segment[name] if isinstance(segment, Mapping) else getattr(segment, name)


def segments_to_turns(segments: Iterable[Any], offset_s: float) -> list[ParsedTurn]:
    """Whisper segments to turns: one turn per non-empty segment, text stripped.

    `offset_s` is added to the times. Segments are never merged by time: Whisper segments are
    nearly contiguous, so a time rule would glue an interviewer's question to the answer that
    follows it before anyone knows who spoke. Speakers are unknown here; `merge_same_speaker`
    (ingest/speakers.py) joins runs once they are labelled. `idx` runs from 0 within this call
    (see `merge_chunk_turns`).
    """
    turns: list[ParsedTurn] = []
    for segment in segments:
        text = str(_field(segment, "text")).strip()
        if not text:
            continue
        start, end = float(_field(segment, "start")), float(_field(segment, "end"))
        turns.append(
            ParsedTurn(len(turns), Speaker.UNKNOWN, None, start + offset_s, end + offset_s, text)
        )
    return turns


def merge_chunk_turns(turn_lists: Iterable[list[ParsedTurn]]) -> list[ParsedTurn]:
    """Concatenate per-chunk turns in order and renumber `idx` from 0."""
    merged = [turn for turns in turn_lists for turn in turns]
    return [replace(turn, idx=i) for i, turn in enumerate(merged)]


# ---------------------------------------------------------------- engines


def groq_sdk(
    settings: Settings, byo_key: str | None = None, *, http_client: httpx.Client | None = None
) -> openai.OpenAI:
    """An OpenAI-SDK client for Groq. A bring-your-own key beats the configured one.

    The key lives only in this client object: it is never logged or stored.
    """
    key = byo_key or (settings.groq_api_key.get_secret_value() if settings.groq_api_key else None)
    if not key:
        raise LlmUnavailableError("no Groq API key is configured, so Groq cannot transcribe audio")
    return openai.OpenAI(
        base_url=REGISTRY["groq"].base_url,
        api_key=key,
        http_client=http_client,
        timeout=_GROQ_TIMEOUT_S,
        # One SDK retry absorbs a transient blip. More would re-upload a ~5 MB chunk again and
        # again on a rate limit, while the real recovery is the pipeline's fall back to the
        # local engine (on TranscriptionUnavailable).
        max_retries=1,
    )


def _failure_reason(status: int | None) -> str:
    """Fixed-vocabulary reason for a failed Groq transcription (None: no HTTP answer at all)."""
    if status is None:
        return "unreachable"
    if status == 429:
        return "rate_limited"
    if status >= 500:
        return "server_error"
    return UNUSABLE_STATUS.get(status, "rejected")


def make_groq_transcriber(sdk: openai.OpenAI) -> Transcriber:
    """A transcriber that sends one chunk to Groq's `whisper-large-v3-turbo`.

    Any failure of the request (rate limit, server error, connection, bad key, missing model,
    file too large, a rejected request) raises `TranscriptionUnavailable`, so the caller can
    fall back to the local engine. No SDK exception escapes: it would carry the key.
    """

    def run(path: Path, language: str | None) -> Sequence[Any]:
        failed: str | None = None
        try:
            result = sdk.audio.transcriptions.create(
                model=GROQ_WHISPER_MODEL,
                file=path,
                response_format="verbose_json",
                language=language if language else openai.NOT_GIVEN,
            )
        except openai.APIStatusError as exc:
            failed = _failure_reason(exc.status_code)
        except (openai.OpenAIError, httpx.HTTPError):
            failed = _failure_reason(None)
        # Raised outside the handlers, so the SDK's exception is not attached as context.
        if failed is not None:
            raise TranscriptionUnavailable(failed)
        return getattr(result, "segments", None) or []

    return run


@lru_cache(maxsize=2)
def _local_model(name: str) -> Any:
    from faster_whisper import WhisperModel  # lazy: importing it loads ctranslate2

    # CPU + int8 runs anywhere and needs no CUDA libraries; the model downloads on first use.
    return WhisperModel(name, device="cpu", compute_type="int8")


def decode_pcm16k(path: Path) -> Any:
    """`path` as 16 kHz mono float32 samples, decoded by ffmpeg.

    faster-whisper's own decoder calls PyAV with arguments newer PyAV releases removed
    (`av.open(..., metadata_errors=...)` fails on PyAV 15+), so the app decodes with the
    ffmpeg it already requires and hands the model the samples.
    """
    import numpy as np

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise FfmpegMissing(INSTALL_HINT)
    command = [
        ffmpeg, "-nostdin", "-v", "error", "-i", str(path),
        "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-",
    ]  # fmt: skip
    done = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, check=False)
    if done.returncode != 0:
        stderr = done.stderr.decode("utf-8", errors="replace").strip()
        raise FfmpegError(stderr[-_STDERR_TAIL_CHARS:] or f"ffmpeg exited with {done.returncode}")
    return np.frombuffer(done.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def make_local_transcriber(settings: Settings) -> Transcriber:
    """A transcriber that runs faster-whisper on this machine (`whisper_local_model`)."""
    model_name = settings.whisper_local_model

    def run(path: Path, language: str | None) -> Sequence[Any]:
        segments, _info = _local_model(model_name).transcribe(
            decode_pcm16k(path), language=language, vad_filter=True
        )
        return list(segments)  # faster-whisper decodes lazily; consume it here

    return run


def groq_transcription_allowed(
    settings: Settings, privacy_mode: str | None = None, *, byo_groq_key: str | None = None
) -> bool:
    """True when interview audio may go to Groq under the effective privacy mode.

    `privacy_mode` (the project's) can only tighten the configured mode, as in the LLM client.
    With a bring-your-own key, `groq_zdr_confirmed` is ignored: the operator's zero-retention
    confirmation covers the operator's Groq organisation, not the visitor's (fail closed).
    """
    chain = allowed_chain(
        "fast",
        effective_privacy_mode(settings.privacy_mode, privacy_mode),
        settings.groq_zdr_confirmed and not byo_groq_key,
        "interview",
        settings.allow_training_providers_for_non_personal,
    )
    return any(p == "groq" and not REGISTRY[p].trains_on_inputs for p, _ in chain)


def _require_groq_allowed(
    settings: Settings, privacy_mode: str | None = None, byo_groq_key: str | None = None
) -> None:
    if not groq_transcription_allowed(settings, privacy_mode, byo_groq_key=byo_groq_key):
        raise PrivacyViolation(
            "refusing to send interview audio to Groq in this privacy mode; "
            "use the local engine or confirm Groq zero data retention"
        )


def transcribe(
    chunks: Sequence[Chunk],
    engine: Engine,
    language: str | None,
    *,
    groq_transcriber: Transcriber | None = None,
    local_transcriber: Transcriber | None = None,
    settings: Settings | None = None,
    byo_groq_key: str | None = None,
    privacy_mode: str | None = None,
) -> list[ParsedTurn]:
    """Transcribe re-encoded chunks into turns with unknown speakers.

    Times are in the original recording's timeline (each chunk's `offset_s` is added) and
    `idx` is contiguous from 0. The two transcribers are injection points for tests; the
    defaults call Groq or faster-whisper. Deleting the audio is `finalize_audio`'s job.
    `privacy_mode` is the project's mode: it can tighten the configured one, never loosen it.
    """
    settings = settings or get_settings()
    if engine == "groq":
        _require_groq_allowed(settings, privacy_mode, byo_groq_key)
        run = groq_transcriber or make_groq_transcriber(groq_sdk(settings, byo_groq_key))
    elif engine == "local":
        run = local_transcriber or make_local_transcriber(settings)
    else:
        raise ValueError(f"unknown transcription engine: {engine!r}")
    return merge_chunk_turns(
        segments_to_turns(run(chunk.path, language), chunk.offset_s) for chunk in chunks
    )


# ---------------------------------------------------------------- deleting the audio


def finalize_audio(src: Path, keep_audio: bool) -> datetime | None:
    """Delete the uploaded audio unless `keep_audio`; return when it was deleted (UTC).

    Call it only after transcription succeeded, and store the result in
    `Interview.audio_deleted_at`. Returns None when the audio is kept. A file that is already
    gone counts as deleted. A deletion that fails raises, so no timestamp is ever recorded for
    audio that still exists.
    """
    if keep_audio:
        return None
    src.unlink(missing_ok=True)
    return datetime.now(UTC)
