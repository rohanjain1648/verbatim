"""Fixtures for the ingest tests: a generated stereo 44.1 kHz tone to re-encode."""

import math
import struct
import wave
from pathlib import Path

import pytest

TONE_RATE = 44_100
TONE_SECONDS = 3


@pytest.fixture(scope="session")
def tone_3s(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A 3 s, 16-bit PCM, 44.1 kHz stereo WAV (440 Hz left, 660 Hz right).

    Stereo at 44.1 kHz on purpose: re-encoding to mono 16 kHz then really changes the audio.
    """
    path = tmp_path_factory.mktemp("audio") / "tone_3s.wav"
    amplitude = 8000
    frames = bytearray()
    for n in range(TONE_RATE * TONE_SECONDS):
        t = n / TONE_RATE
        left = int(amplitude * math.sin(2 * math.pi * 440 * t))
        right = int(amplitude * math.sin(2 * math.pi * 660 * t))
        frames += struct.pack("<hh", left, right)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(TONE_RATE)
        wav.writeframes(bytes(frames))
    return path
