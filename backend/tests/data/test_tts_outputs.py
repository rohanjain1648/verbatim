"""Audio duration check for TTS-rendered Fournil interviews (Task 24)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

FOURNIL = Path(__file__).resolve().parents[3] / "data" / "fournil"
_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.DOTALL)


def _duration_seconds(mp3_path: Path) -> float:
    if shutil.which("ffprobe"):
        out = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "json",
                str(mp3_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return float(json.loads(out)["format"]["duration"])
    err = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(mp3_path)],
        capture_output=True,
        text=True,
        check=False,
    ).stderr
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    assert m, err
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def _script_word_count(script_path: Path) -> int:
    raw = script_path.read_text(encoding="utf-8").replace("\r\n", "\n")
    m = _FRONT_MATTER.match(raw)
    body = m.group(2) if m else raw
    words = 0
    for line in body.splitlines():
        if ":" in line:
            _, spoken = line.split(":", 1)
            words += len(spoken.split())
    return words


@pytest.mark.ffmpeg
def test_audio_durations_match_scripts():
    audio_dir = FOURNIL / "audio"
    scripts_dir = FOURNIL / "scripts"
    for idx in range(1, 9):
        mp3 = audio_dir / f"interview_{idx:02d}.mp3"
        script = scripts_dir / f"interview_{idx:02d}.md"
        if idx == 8 and not mp3.is_file():
            continue  # French: rendered only where a French TTS voice is installed
        assert mp3.is_file(), f"Missing {mp3}"
        words = _script_word_count(script)
        expected_s = (words / 150.0) * 60.0
        actual_s = _duration_seconds(mp3)
        assert 0.65 * expected_s <= actual_s <= 1.35 * expected_s, (
            mp3.name,
            actual_s,
            expected_s,
        )
