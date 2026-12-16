# AI Disclosure

## 1. Runtime Models, Providers, and Roles

Verbatim uses **only free-tier or local open-weight models** at runtime (`€0.00` total cost). No paid API plans, credits, or payment cards are used.

| Provider | Role | Default Model ID | Plan | Data Policy (`trains_on_inputs`) |
|---|---|---|---|---|
| **Groq** | `strong` (extraction, challenge, narrative, steelman, next-steps) | `openai/gpt-oss-120b` / `llama-3.3-70b-versatile` | Free tier | `trains_on_inputs=False` |
| **Groq** | `second` (cross-family second opinion) | `qwen/qwen3-32b` | Free tier | `trains_on_inputs=False` |
| **Groq** | `fast` (speaker labels, question linter, follow-up checks, translation) | `llama-3.1-8b-instant` | Free tier | `trains_on_inputs=False` |
| **Groq** | Audio transcription | `whisper-large-v3-turbo` | Free tier | `trains_on_inputs=False` |
| **Ollama** | `strong` (local / Sensitive mode / offline fallback) | `qwen3:8b` (`llama3.1:8b` / `qwen2.5:3b` in evals) | Open-weight (local) | `trains_on_inputs=False`, `zero_retention=True` |
| **Ollama** | `second` (cross-family local second opinion) | `gemma3:4b` | Open-weight (local) | `trains_on_inputs=False`, `zero_retention=True` |
| **Ollama** | `fast` (local fast tasks) | `llama3.2:3b` | Open-weight (local) | `trains_on_inputs=False`, `zero_retention=True` |
| **Local** | Local audio transcription | `faster-whisper` (`small` int8) | Open-weight (local) | Local only (`zero_retention=True`) |
| **Local** | PII pseudonymization | Microsoft Presidio + spaCy (`en_core_web_md`, `fr_core_news_md`) | Open-weight (local) | Local only |

Providers whose free tiers train on inputs (`gemini`, `mistral`, `openrouter`) are marked `trains_on_inputs=True` in `verbatim/llm/providers.py` and are **never called with interview content**.

## 2. Runtime Token & Call Statistics

Generated from the real demo seed: `python scripts/disclosure_stats.py data/demo_seed.db` (after `make demo-seed`). Paste its table here; no figures are recorded until then.

## 3. Build-Time AI Tools

- **AI-assisted building:** Claude Code (Anthropic) and Google Antigravity, used to write code, tests, and documentation.
- **LLM-drafted synthetic scripts:** The 8 Fournil bakery discovery interviews (`data/fournil/scripts/interview_01..08.md`, including French `interview_08.md`) and 3 extra transcripts (`data/fournil/extra/extra_1..3.vtt`) were drafted with LLM assistance and verified against planted ground truth (`data/fournil/ground_truth.yaml`).
- **TTS audio dataset generation:** `scripts/tts_render.py` speaks each script turn with a real TTS engine (Kokoro-82M if installed, else Windows SAPI, else espeak-ng) and encodes `data/fournil/audio/interview_01..07.mp3` with ffmpeg. The committed files were rendered with Windows SAPI (David / Zira voices). `interview_08` (French) is only rendered where a French voice is installed.
