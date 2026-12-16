"""Render Fournil interview scripts into spoken MP3 audio (Task 24).

Usage:
    python scripts/tts_render.py [scripts_dir] [--out data/fournil/audio] [--only interview_03]

Each turn is spoken by a real text-to-speech engine, the first one available of:

1. Kokoro-82M (`pip install kokoro soundfile`), voices from `data/fournil/voices.yaml`;
2. Windows SAPI (built into Windows, offline), a male or female installed voice per speaker;
3. espeak-ng on PATH.

Turns are joined with 400 ms of silence and encoded to MP3 by ffmpeg (16 kHz mono, 32 kbps).
There is no synthetic fallback: if no engine can speak a script's language, that script is
skipped and reported, never replaced by placeholder sound.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from scripts_to_vtt import parse_script

SAMPLE_RATE = 16_000
PAUSE_SECONDS = 0.4


class NoVoice(RuntimeError):
    """No installed engine can speak this language."""


def _front_matter_language(raw: str) -> str:
    parts = raw.replace("\r\n", "\n").split("---\n")
    meta = yaml.safe_load(parts[1]) if len(parts) > 2 else {}
    return str((meta or {}).get("language", "en"))


def _female(cfg: dict) -> bool:
    return float(cfg.get("pitch_hz", 160)) >= 170


# ------------------------------------------------------------------ engines


def _kokoro_engine():
    try:
        import numpy as np
        import soundfile as sf
        from kokoro import KPipeline
    except ImportError:
        return None
    pipelines: dict[str, object] = {}

    def speak(text: str, cfg: dict, lang: str, out_wav: Path) -> None:
        code = "f" if lang == "fr" else "a"
        pipe = pipelines.setdefault(code, KPipeline(lang_code=code))
        audio = [chunk for _, _, chunk in pipe(text, voice=cfg.get("voice", "af_heart"))]
        sf.write(str(out_wav), np.concatenate(audio), 24_000)

    return "kokoro", speak


def _sapi_voices() -> list[dict]:
    if sys.platform != "win32" or not shutil.which("powershell"):
        return []
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$s.GetInstalledVoices()|%{$_.VoiceInfo}|"
        "select Name,@{n='Culture';e={$_.Culture.Name}},@{n='Gender';e={$_.Gender.ToString()}}|"
        "ConvertTo-Json -Compress"
    )
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True, text=True, check=False,
    ).stdout.strip()
    if not out:
        return []
    data = json.loads(out)
    return data if isinstance(data, list) else [data]


def _sapi_engine():
    voices = _sapi_voices()
    if not voices:
        return None

    def pick(lang: str, female: bool) -> str:
        same_lang = [v for v in voices if v["Culture"].lower().startswith(lang)]
        if not same_lang:
            raise NoVoice(f"no Windows voice for language {lang!r}")
        wanted = "Female" if female else "Male"
        return next((v["Name"] for v in same_lang if v["Gender"] == wanted), same_lang[0]["Name"])

    def speak(text: str, cfg: dict, lang: str, out_wav: Path) -> None:
        text_file = out_wav.with_suffix(".txt")
        text_file.write_text(text, encoding="utf-8")
        script = (
            "Add-Type -AssemblyName System.Speech;"
            "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
            f"$s.SelectVoice('{pick(lang, _female(cfg))}');"
            f"$s.SetOutputToWaveFile('{out_wav}');"
            f"$s.Speak([IO.File]::ReadAllText('{text_file}',[Text.Encoding]::UTF8));"
            "$s.Dispose()"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)

    return "windows-sapi", speak


def _espeak_engine():
    exe = shutil.which("espeak-ng")
    if not exe:
        return None

    def speak(text: str, cfg: dict, lang: str, out_wav: Path) -> None:
        voice = f"{lang}+{'f3' if _female(cfg) else 'm3'}"
        subprocess.run([exe, "-v", voice, "-s", "155", "-w", str(out_wav), text], check=True)

    return "espeak-ng", speak


def pick_engine():
    for make in (_kokoro_engine, _sapi_engine, _espeak_engine):
        engine = make()
        if engine is not None:
            return engine
    raise SystemExit("No TTS engine found: install kokoro, run on Windows, or install espeak-ng")


# ------------------------------------------------------------------ rendering


def render_script_to_mp3(script_path: Path, out_mp3: Path, voices_cfg: dict, engine) -> Path:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required to encode Fournil MP3 files")
    _, speak = engine
    raw = script_path.read_text(encoding="utf-8")
    lang = _front_matter_language(raw)
    speakers = voices_cfg.get("speakers") or {}
    turns = parse_script(raw)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        silence = tmp_dir / "pause.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
             f"anullsrc=r={SAMPLE_RATE}:cl=mono", "-t", str(PAUSE_SECONDS), str(silence)],
            check=True,
        )  # fmt: skip
        parts: list[Path] = []
        for idx, (speaker, utterance) in enumerate(turns):
            wav = tmp_dir / f"turn_{idx:03d}.wav"
            speak(utterance, speakers.get(speaker) or {}, lang, wav)
            norm = tmp_dir / f"turn_{idx:03d}.norm.wav"
            subprocess.run(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(wav),
                 "-ac", "1", "-ar", str(SAMPLE_RATE), str(norm)],
                check=True,
            )  # fmt: skip
            parts += [norm, silence] if idx + 1 < len(turns) else [norm]
        listing = tmp_dir / "list.txt"
        listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
             "-i", str(listing), "-ac", "1", "-ar", str(SAMPLE_RATE), "-b:a", "32k", str(out_mp3)],
            check=True,
        )  # fmt: skip
    return out_mp3


def render_all(
    scripts_dir: Path, out_dir: Path, voices_path: Path, only: list[str] | None = None
) -> tuple[list[Path], list[str]]:
    voices_cfg = yaml.safe_load(voices_path.read_text(encoding="utf-8"))
    engine = pick_engine()
    print(f"TTS engine: {engine[0]}")
    written, skipped = [], []
    for script in sorted(scripts_dir.glob("interview_*.md")):
        if only and script.stem not in only:
            continue
        try:
            written.append(render_script_to_mp3(script, out_dir / f"{script.stem}.mp3", voices_cfg, engine))
            print(f"  {script.stem}: ok")
        except NoVoice as exc:
            skipped.append(f"{script.stem}: {exc}")
            print(f"  {script.stem}: SKIPPED ({exc})")
    return written, skipped


def main() -> None:
    parser = argparse.ArgumentParser(description="Render Fournil interview scripts to MP3")
    parser.add_argument("scripts_dir", type=Path, nargs="?", default=ROOT / "data/fournil/scripts")
    parser.add_argument("--out", type=Path, default=ROOT / "data/fournil/audio")
    parser.add_argument("--voices", type=Path, default=ROOT / "data/fournil/voices.yaml")
    parser.add_argument("--only", nargs="*", help="interview stems to render, e.g. interview_03")
    args = parser.parse_args()
    _, skipped = render_all(args.scripts_dir, args.out, args.voices, args.only)
    if skipped:
        print("Not rendered (no voice for their language):\n  " + "\n  ".join(skipped))


if __name__ == "__main__":
    main()
