import json
import re
import shutil
import subprocess
import sys
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import openai
import pytest
from pydantic import SecretStr

from verbatim.config import Settings
from verbatim.domain import ParsedTurn, Speaker
from verbatim.ingest import audio
from verbatim.ingest.audio import (
    Chunk,
    FfmpegError,
    FfmpegMissing,
    TranscriptionUnavailable,
    finalize_audio,
    groq_sdk,
    make_groq_transcriber,
    make_local_transcriber,
    merge_chunk_turns,
    reencode,
    reencoded_chunks,
    segments_to_turns,
    transcribe,
)
from verbatim.llm.client import LlmUnavailableError, PrivacyViolation


def seg(start: float, end: float, text: str) -> dict:
    return {"start": start, "end": end, "text": text}


def settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def probe(path: Path) -> tuple[int, int]:
    """(channels, sample rate) of an audio file, via ffprobe, else via `ffmpeg -i` stderr."""
    if shutil.which("ffprobe"):
        out = subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "a:0",
                "-show_entries", "stream=channels,sample_rate", "-of", "json", str(path),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout  # fmt: skip
        stream = json.loads(out)["streams"][0]
        return int(stream["channels"]), int(stream["sample_rate"])
    err = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path)], check=False, capture_output=True, text=True
    ).stderr
    match = re.search(r"Audio: .*?, (\d+) Hz, (mono|stereo)", err)
    assert match, err
    return (1 if match.group(2) == "mono" else 2), int(match.group(1))


# ---------------------------------------------------------------- ffmpeg re-encode


@pytest.mark.ffmpeg
def test_reencode_produces_mono_16k_chunks(tmp_path, tone_3s):
    assert probe(tone_3s) == (2, 44100)  # the source really is stereo 44.1 kHz
    chunks = reencode(tone_3s, tmp_path)
    assert len(chunks) == 1
    assert chunks[0].offset_s == 0 and probe(chunks[0].path) == (1, 16000)
    assert chunks[0].path.suffix == ".mp3" and chunks[0].path.parent == tmp_path


@pytest.mark.ffmpeg
def test_reencode_splits_into_segments_with_offsets(tmp_path, tone_3s):
    chunks = reencode(tone_3s, tmp_path, chunk_seconds=1)
    assert [c.offset_s for c in chunks] == [0, 1, 2]
    assert [c.path.name for c in chunks] == sorted(c.path.name for c in chunks)
    assert all(probe(c.path) == (1, 16000) for c in chunks)


@pytest.mark.ffmpeg
def test_reencode_creates_missing_destination_dir(tmp_path, tone_3s):
    chunks = reencode(tone_3s, tmp_path / "a" / "b")
    assert chunks[0].path.exists()


@pytest.mark.ffmpeg
def test_reencode_raises_ffmpeg_error_with_stderr_tail_on_bad_input(tmp_path):
    not_audio = tmp_path / "notes.wav"
    not_audio.write_text("this is not audio", encoding="utf-8")
    with pytest.raises(FfmpegError) as caught:
        reencode(not_audio, tmp_path / "out")
    assert str(caught.value).strip()  # carries ffmpeg's own message


def test_reencode_without_ffmpeg_raises_with_install_hint(tmp_path, monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda name: None)

    def no_subprocess(*args, **kwargs):
        raise AssertionError("ffmpeg must not be launched when it is not installed")

    monkeypatch.setattr(audio.subprocess, "run", no_subprocess)
    with pytest.raises(FfmpegMissing, match=r"(?i)install"):
        reencode(tmp_path / "in.wav", tmp_path)


def test_reencode_runs_ffmpeg_without_a_shell(tmp_path, monkeypatch):
    seen: dict = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"], seen["kwargs"] = cmd, kwargs
        (tmp_path / "chunk_0000.mp3").write_bytes(b"x")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(audio.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(audio.subprocess, "run", fake_run)
    chunks = reencode(tmp_path / "in.wav", tmp_path)
    cmd = seen["cmd"]
    assert isinstance(cmd, list) and not seen["kwargs"].get("shell")
    for flag, value in [("-ac", "1"), ("-ar", "16000"), ("-b:a", "32k"), ("-segment_time", "1200")]:
        assert cmd[cmd.index(flag) + 1] == value
    assert [c.offset_s for c in chunks] == [0]


def test_reencode_drops_a_trailing_sliver_but_never_the_first_chunk(tmp_path, monkeypatch):
    def fake_run(sizes):
        def run(cmd, **kwargs):
            for i, size in enumerate(sizes):
                (tmp_path / f"chunk_{i:04d}.mp3").write_bytes(b"x" * size)
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        return run

    monkeypatch.setattr(audio.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(audio.subprocess, "run", fake_run([4256, 4256, 512]))
    chunks = reencode(tmp_path / "in.wav", tmp_path)
    assert [c.offset_s for c in chunks] == [0, 1200]
    assert [p.name for p in sorted(tmp_path.glob("chunk_*.mp3"))] == [c.path.name for c in chunks]
    monkeypatch.setattr(audio.subprocess, "run", fake_run([300]))
    assert [c.offset_s for c in reencode(tmp_path / "in.wav", tmp_path)] == [0]


def test_reencode_with_no_output_raises_ffmpeg_error(tmp_path, monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(
        audio.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, b"", b"")
    )
    with pytest.raises(FfmpegError, match="no audio"):
        reencode(tmp_path / "in.wav", tmp_path)


@pytest.mark.ffmpeg
def test_reencoded_chunks_cleans_up_its_temp_dir(tone_3s):
    with reencoded_chunks(tone_3s) as chunks:
        folder = chunks[0].path.parent
        assert chunks[0].path.exists()
    assert not folder.exists()


@pytest.mark.ffmpeg
def test_reencoded_chunks_cleans_up_when_the_body_raises(tone_3s):
    folder = None
    with pytest.raises(RuntimeError, match="boom"), reencoded_chunks(tone_3s) as chunks:
        folder = chunks[0].path.parent
        raise RuntimeError("boom")
    assert folder is not None and not folder.exists()


# ---------------------------------------------------------------- segments to turns


def test_segments_become_turns_and_offset():
    turns = segments_to_turns([seg(0, 2, "a"), seg(2.4, 3, "b"), seg(5, 6, "c")], offset_s=1200)
    assert [(t.start_s, t.text) for t in turns] == [(1200, "a"), (1202.4, "b"), (1205, "c")]
    assert [t.end_s for t in turns] == [1202, 1203, 1206]


def test_touching_segments_are_never_merged_by_time():
    # Near-contiguous segments are where a question meets its answer: they must stay separate.
    turns = segments_to_turns([seg(0, 2, "Q?"), seg(2, 2.5, "A."), seg(2.5, 4, "More.")], 0)
    assert [(t.idx, t.start_s, t.end_s, t.text) for t in turns] == [
        (0, 0, 2, "Q?"),
        (1, 2, 2.5, "A."),
        (2, 2.5, 4, "More."),
    ]


def test_turn_fields_are_unknown_speaker_and_contiguous_idx():
    turns = segments_to_turns([seg(0, 1, "a"), seg(5, 6, "b"), seg(10, 11, "c")], offset_s=0)
    assert [t.idx for t in turns] == [0, 1, 2]
    assert all(t.speaker is Speaker.UNKNOWN and t.raw_speaker is None for t in turns)
    assert all(isinstance(t, ParsedTurn) for t in turns)


def test_segments_accept_objects_strip_text_and_skip_empty():
    segments = [
        types.SimpleNamespace(start=0.0, end=1.0, text="  Hello there. "),
        types.SimpleNamespace(start=1.0, end=1.5, text="   "),
        types.SimpleNamespace(start=9.0, end=9.5, text=""),
        types.SimpleNamespace(start=20.0, end=21.0, text=" Bye."),
    ]
    turns = segments_to_turns(segments, offset_s=0)
    assert [(t.idx, t.start_s, t.end_s, t.text) for t in turns] == [
        (0, 0.0, 1.0, "Hello there."),
        (1, 20.0, 21.0, "Bye."),
    ]


def test_an_empty_segment_leaves_no_hole_in_idx():
    turns = segments_to_turns([seg(0, 1, "a"), seg(1, 4, " "), seg(5, 6, "b")], offset_s=0)
    assert [(t.idx, t.text) for t in turns] == [(0, "a"), (1, "b")]


def test_no_segments_gives_no_turns():
    assert segments_to_turns([], offset_s=0) == []


def test_merge_chunk_turns_renumbers_across_chunks():
    first = segments_to_turns([seg(0, 1, "a"), seg(5, 6, "b")], offset_s=0)
    second = segments_to_turns([seg(0, 1, "c")], offset_s=1200)
    merged = merge_chunk_turns([first, [], second])
    assert [(t.idx, t.start_s, t.text) for t in merged] == [(0, 0, "a"), (1, 5, "b"), (2, 1200, "c")]


# ---------------------------------------------------------------- transcribe()


def two_chunks(tmp_path: Path) -> list[Chunk]:
    return [Chunk(tmp_path / "chunk_0000.mp3", 0), Chunk(tmp_path / "chunk_0001.mp3", 1200)]


def test_transcribe_local_offsets_each_chunk_and_renumbers(tmp_path):
    chunks = two_chunks(tmp_path)
    by_path = {
        chunks[0].path: [seg(0, 2, "first"), seg(6, 8, "second")],
        chunks[1].path: [seg(1, 3, "third")],
    }
    calls: list[tuple[Path, str | None]] = []

    def local(path: Path, language: str | None):
        calls.append((path, language))
        return by_path[path]

    def groq(path: Path, language: str | None):
        raise AssertionError("the local engine must not call Groq")

    turns = transcribe(
        chunks, "local", "fr", groq_transcriber=groq, local_transcriber=local, settings=settings()
    )
    assert calls == [(chunks[0].path, "fr"), (chunks[1].path, "fr")]
    assert [(t.idx, t.start_s, t.end_s, t.text) for t in turns] == [
        (0, 0, 2, "first"),
        (1, 6, 8, "second"),
        (2, 1201, 1203, "third"),
    ]
    assert all(t.speaker is Speaker.UNKNOWN for t in turns)


def test_transcribe_groq_uses_the_groq_transcriber_and_auto_language(tmp_path):
    chunks = two_chunks(tmp_path)[:1]
    seen: list[str | None] = []

    def groq(path: Path, language: str | None):
        seen.append(language)
        return [seg(0, 1, "hi")]

    turns = transcribe(chunks, "groq", None, groq_transcriber=groq, settings=settings())
    assert seen == [None] and [t.text for t in turns] == ["hi"]


def test_transcribe_rejects_an_unknown_engine(tmp_path):
    with pytest.raises(ValueError, match="engine"):
        transcribe(two_chunks(tmp_path), "gemini", None, settings=settings())  # type: ignore[arg-type]


def test_groq_is_refused_in_sensitive_mode_without_zero_retention(tmp_path):
    def groq(path: Path, language: str | None):
        raise AssertionError("audio must not leave the machine")

    with pytest.raises(PrivacyViolation):
        transcribe(
            two_chunks(tmp_path),
            "groq",
            None,
            groq_transcriber=groq,
            settings=settings(privacy_mode="sensitive"),
        )


def test_sensitive_mode_allows_groq_only_with_zero_retention_and_local_always(tmp_path):
    chunks = two_chunks(tmp_path)[:1]
    sensitive = settings(privacy_mode="sensitive", groq_zdr_confirmed=True)
    turns = transcribe(
        chunks, "groq", None, groq_transcriber=lambda p, lang: [seg(0, 1, "ok")], settings=sensitive
    )
    assert [t.text for t in turns] == ["ok"]
    turns = transcribe(
        chunks,
        "local",
        None,
        local_transcriber=lambda p, lang: [seg(0, 1, "local")],
        settings=settings(privacy_mode="sensitive"),
    )
    assert [t.text for t in turns] == ["local"]


def test_groq_engine_without_any_key_is_unavailable_and_makes_no_request(tmp_path):
    with pytest.raises(LlmUnavailableError):
        transcribe(two_chunks(tmp_path), "groq", None, settings=settings())


# ---------------------------------------------------------------- the Groq default


VERBOSE_REPLY = {
    "task": "transcribe",
    "language": "french",
    "duration": 4.0,
    "text": " Bonjour. Oui.",
    "segments": [
        {"id": 0, "start": 0.0, "end": 1.5, "text": " Bonjour."},
        {"id": 1, "start": 3.0, "end": 4.0, "text": " Oui."},
    ],
}


def groq_sdk_on(handler, settings_: Settings | None = None, byo: str | None = None):
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return groq_sdk(settings_ or settings(groq_api_key=SecretStr("gsk_env")), byo, http_client=http)


def test_default_groq_transcriber_asks_whisper_large_v3_turbo_for_verbose_json(tmp_path):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=VERBOSE_REPLY)

    chunk = tmp_path / "chunk_0000.mp3"
    chunk.write_bytes(b"fake mp3 bytes")
    run = make_groq_transcriber(groq_sdk_on(handler))
    segments = run(chunk, "fr")
    request = requests[0]
    body = request.content.decode("latin-1")
    assert request.url.host == "api.groq.com"
    assert request.url.path.endswith("/audio/transcriptions")
    assert request.headers["authorization"] == "Bearer gsk_env"
    assert 'name="model"' in body and "whisper-large-v3-turbo" in body
    assert 'name="response_format"' in body and "verbose_json" in body
    assert re.search(r'name="language"\r\n\r\nfr\r\n', body)
    assert "fake mp3 bytes" in body
    assert [(s.start, s.end, s.text) for s in segments] == [
        (0.0, 1.5, " Bonjour."),
        (3.0, 4.0, " Oui."),
    ]
    assert [t.text for t in segments_to_turns(segments, 0)] == ["Bonjour.", "Oui."]


def test_default_groq_transcriber_omits_language_when_automatic(tmp_path):
    bodies: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(request.content.decode("latin-1"))
        return httpx.Response(200, json=VERBOSE_REPLY)

    chunk = tmp_path / "chunk_0000.mp3"
    chunk.write_bytes(b"x")
    make_groq_transcriber(groq_sdk_on(handler))(chunk, None)
    assert 'name="language"' not in bodies[0]


def test_a_bring_your_own_key_wins_over_the_configured_one():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["authorization"])
        return httpx.Response(200, json=VERBOSE_REPLY)

    sdk = groq_sdk_on(handler, byo="gsk_byo")
    sdk.audio.transcriptions.create(model="whisper-large-v3-turbo", file=("a.mp3", b"x"))
    assert seen == ["Bearer gsk_byo"]


def test_groq_sdk_without_a_key_raises_before_any_request():
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request without a key")

    with pytest.raises(LlmUnavailableError):
        groq_sdk_on(handler, settings())


def test_groq_sdk_points_at_the_groq_endpoint():
    sdk = groq_sdk(settings(groq_api_key=SecretStr("gsk_env")))
    assert isinstance(sdk, openai.OpenAI) and sdk.base_url.host == "api.groq.com"


GROQ_KEY = "gsk_env"


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (429, "rate_limited"),
        (500, "server_error"),
        (503, "server_error"),
        (401, "auth_failed"),
        (403, "forbidden"),
        (404, "model_not_found"),
        (413, "request_too_large"),
        (400, "rejected"),
    ],
)
def test_groq_transcription_failure_is_clean(tmp_path, status, reason):
    def handler(request: httpx.Request) -> httpx.Response:
        body = {"error": {"message": f"nope, Bearer {GROQ_KEY}", "type": "x"}}
        return httpx.Response(status, json=body, headers={"authorization": f"Bearer {GROQ_KEY}"})

    chunk = tmp_path / "chunk_0000.mp3"
    chunk.write_bytes(b"x")
    sdk = groq_sdk_on(handler).with_options(max_retries=0)  # the SDK's own retries would sleep
    with pytest.raises(TranscriptionUnavailable) as caught:
        make_groq_transcriber(sdk)(chunk, "fr")
    exc = caught.value
    assert isinstance(exc, LlmUnavailableError) and exc.reason == reason
    assert not isinstance(exc, openai.OpenAIError)
    for text in (str(exc), repr(exc), *map(str, exc.args)):
        assert GROQ_KEY not in text and "Bearer" not in text and "://" not in text
        assert "Request" not in text and "Response" not in text
    assert exc.__cause__ is None and exc.__context__ is None


def test_groq_transcription_connection_failure_is_clean(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"no route (Bearer {GROQ_KEY})", request=request)

    chunk = tmp_path / "chunk_0000.mp3"
    chunk.write_bytes(b"x")
    sdk = groq_sdk_on(handler).with_options(max_retries=0)
    with pytest.raises(TranscriptionUnavailable) as caught:
        make_groq_transcriber(sdk)(chunk, None)
    exc = caught.value
    assert exc.reason == "unreachable" and GROQ_KEY not in str(exc)
    assert exc.__cause__ is None and exc.__context__ is None


def test_a_groq_failure_propagates_through_transcribe_for_the_caller_to_fall_back(tmp_path):
    def groq(path: Path, language: str | None):
        raise TranscriptionUnavailable("rate_limited")

    with pytest.raises(TranscriptionUnavailable):
        transcribe(two_chunks(tmp_path), "groq", None, groq_transcriber=groq, settings=settings())


# ---------------------------------------------------------------- the local default


def test_local_model_defaults_to_small():
    assert settings().whisper_local_model == "small"


@pytest.fixture
def fake_faster_whisper(monkeypatch):
    """A stand-in `faster_whisper` module: nothing is downloaded or loaded."""
    built: list[tuple] = []
    transcribed: list[tuple] = []

    class FakeModel:
        def __init__(self, name, **kwargs):
            built.append((name, kwargs))

        def transcribe(self, path, **kwargs):
            transcribed.append((path, kwargs))
            gen = (types.SimpleNamespace(start=i, end=i + 0.5, text=f" s{i}") for i in range(2))
            return gen, types.SimpleNamespace(language="fr")

    monkeypatch.setitem(
        sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeModel)
    )
    monkeypatch.setattr(audio, "decode_pcm16k", lambda path: f"pcm:{path}")
    audio._local_model.cache_clear()
    yield built, transcribed
    audio._local_model.cache_clear()


def test_default_local_transcriber_runs_faster_whisper_int8_and_loads_the_model_once(
    tmp_path, fake_faster_whisper
):
    built, transcribed = fake_faster_whisper
    run = make_local_transcriber(settings(whisper_local_model="tiny"))
    first = run(tmp_path / "a.mp3", "fr")
    second = run(tmp_path / "b.mp3", None)
    assert built == [("tiny", {"device": "cpu", "compute_type": "int8"})]
    assert [s.text for s in first] == [" s0", " s1"] and len(second) == 2  # generator consumed
    assert transcribed[0][0] == f"pcm:{tmp_path / 'a.mp3'}"  # samples, never a path for PyAV
    assert transcribed[0][1]["language"] == "fr" and transcribed[1][1]["language"] is None


def test_transcribe_local_default_goes_through_faster_whisper(tmp_path, fake_faster_whisper):
    turns = transcribe(
        two_chunks(tmp_path)[:1], "local", "en", settings=settings(whisper_local_model="tiny")
    )
    assert [t.text for t in turns] == ["s0", "s1"]


@pytest.mark.ffmpeg
def test_decode_pcm16k_returns_16khz_float_samples(tmp_path):
    src = tmp_path / "tone.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
         "-ar", "44100", str(src)],
        check=True,
    )  # fmt: skip
    samples = audio.decode_pcm16k(src)
    assert samples.dtype.name == "float32" and 15_500 < len(samples) < 16_500
    assert 0 < float(abs(samples).max()) <= 1.0


# ---------------------------------------------------------------- deleting the audio


def test_finalize_audio_deletes_the_source_and_reports_when(tmp_path):
    src = tmp_path / "interview.m4a"
    src.write_bytes(b"audio")
    before = datetime.now(UTC)
    deleted_at = finalize_audio(src, keep_audio=False)
    assert not src.exists()
    assert deleted_at is not None and deleted_at.tzinfo is not None
    assert before - timedelta(seconds=1) <= deleted_at <= datetime.now(UTC) + timedelta(seconds=1)


def test_finalize_audio_keeps_the_file_when_asked(tmp_path):
    src = tmp_path / "interview.m4a"
    src.write_bytes(b"audio")
    assert finalize_audio(src, keep_audio=True) is None
    assert src.read_bytes() == b"audio"


def test_finalize_audio_tolerates_an_already_missing_file(tmp_path):
    assert finalize_audio(tmp_path / "gone.m4a", keep_audio=False) is not None


# ---------------------------------------------------------------- Task 11b: privacy override


def _refuse(path: Path, language: str | None):
    raise AssertionError("audio must not leave the machine")


def test_the_project_privacy_override_tightens_groq_transcription(tmp_path):
    with pytest.raises(PrivacyViolation):
        transcribe(
            two_chunks(tmp_path),
            "groq",
            None,
            groq_transcriber=_refuse,
            settings=settings(),  # standard Settings
            privacy_mode="sensitive",  # the project is sensitive
        )


def test_a_standard_override_never_loosens_sensitive_settings(tmp_path):
    with pytest.raises(PrivacyViolation):
        transcribe(
            two_chunks(tmp_path),
            "groq",
            None,
            groq_transcriber=_refuse,
            settings=settings(privacy_mode="sensitive"),
            privacy_mode="standard",
        )


def test_an_unknown_privacy_override_fails_closed(tmp_path):
    with pytest.raises(ValueError, match="privacy_mode"):
        transcribe(
            two_chunks(tmp_path), "groq", None, groq_transcriber=_refuse,
            settings=settings(), privacy_mode="Sensitive",
        )  # fmt: skip


def test_a_byo_key_never_inherits_the_operators_zero_retention_for_audio(tmp_path):
    zdr = settings(privacy_mode="sensitive", groq_zdr_confirmed=True)
    with pytest.raises(PrivacyViolation):
        transcribe(
            two_chunks(tmp_path), "groq", None, groq_transcriber=_refuse,
            settings=zdr, byo_groq_key="gsk_visitor",
        )  # fmt: skip
    ok = lambda p, lang: [seg(0, 1, "ok")]
    turns = transcribe(two_chunks(tmp_path)[:1], "groq", None, groq_transcriber=ok, settings=zdr)
    assert [t.text for t in turns] == ["ok"]


def test_groq_transcription_allowed_reports_the_rule():
    assert audio.groq_transcription_allowed(settings())
    assert not audio.groq_transcription_allowed(settings(), "sensitive")
    zdr = settings(groq_zdr_confirmed=True)
    assert audio.groq_transcription_allowed(zdr, "sensitive")
    assert not audio.groq_transcription_allowed(zdr, "sensitive", byo_groq_key="gsk_v")


def test_groq_transcription_sdk_retries_once_only():
    sdk = groq_sdk(settings(groq_api_key=SecretStr("gsk_env")))
    assert sdk.max_retries == 1
