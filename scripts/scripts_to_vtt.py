"""Convert Markdown interview scripts (`Name: text` per turn) into WebVTT with `<v Name>` tags.

Timestamps are paced at 150 words per minute (2.5 words/s), with a short pause between turns and
a minimum cue length of 1.5 s.
"""

import re
import sys
from pathlib import Path

WORDS_PER_SECOND = 150.0 / 60.0
TURN_PAUSE_S = 0.4
MIN_DURATION_S = 1.5

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.DOTALL)
_TURN_LINE = re.compile(r"^([A-Za-zÀ-ÿ0-9 _.'\-]+):\s+(.+)$")


def _fmt_ts(seconds: float) -> str:
    ms_total = round(seconds * 1000)
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{ms:03d}"


def parse_script(markdown: str) -> list[tuple[str, str]]:
    text = markdown.replace("\r\n", "\n")
    m = _FRONT_MATTER.match(text)
    body = m.group(2) if m else text
    turns: list[tuple[str, str]] = []
    for raw in body.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        hit = _TURN_LINE.match(line)
        if hit:
            turns.append((hit.group(1).strip(), hit.group(2).strip()))
    return turns


def script_to_vtt(markdown: str) -> str:
    cues = ["WEBVTT", ""]
    cursor = 0.0
    for idx, (speaker, utterance) in enumerate(parse_script(markdown), start=1):
        words = max(1, len(utterance.split()))
        duration = max(MIN_DURATION_S, words / WORDS_PER_SECOND)
        start, end = cursor, cursor + duration
        cues.append(str(idx))
        cues.append(f"{_fmt_ts(start)} --> {_fmt_ts(end)}")
        cues.append(f"<v {speaker}>{utterance}</v>")
        cues.append("")
        cursor = end + TURN_PAUSE_S
    return "\n".join(cues)


def convert_all(
    scripts_dir: Path = Path("data/fournil/scripts"),
    transcripts_dir: Path = Path("data/fournil/transcripts"),
) -> list[Path]:
    transcripts_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for src in sorted(scripts_dir.glob("interview_*.md")):
        dst = transcripts_dir / f"{src.stem}.vtt"
        dst.write_text(script_to_vtt(src.read_text(encoding="utf-8")), encoding="utf-8")
        written.append(dst)
    return written


if __name__ == "__main__":
    s_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/fournil/scripts")
    t_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("data/fournil/transcripts")
    convert_all(s_dir, t_dir)
