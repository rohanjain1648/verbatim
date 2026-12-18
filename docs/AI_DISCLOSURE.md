# AI Disclosure

## 1. Runtime Models, Providers, and Roles

Verbatim uses **only free-tier or local open-weight models** at runtime (`€0.00` total cost). No paid API plans, credits, or payment cards are used.

| Provider | Role | Default Model ID | Plan | Data Policy (`trains_on_inputs`) |
|---|---|---|---|---|
| **Groq** | `strong` (extraction, challenge, narrative, steelman, next-steps) | `openai/gpt-oss-120b` | Free tier | `trains_on_inputs=False` |
| **Groq** | `second` (cross-family second opinion) | `qwen/qwen3-32b` | Free tier | `trains_on_inputs=False` |
| **Groq** | `fast` (speaker labels, question linter, follow-up checks, translation) | `llama-3.1-8b-instant` | Free tier | `trains_on_inputs=False` |
| **Groq** | Audio transcription | `whisper-large-v3-turbo` | Free tier | `trains_on_inputs=False` |
| **Ollama** | `strong` (local / Sensitive mode / offline fallback) | `qwen3:8b` (`qwen3:4b` in the `local-small` eval profile) | Open-weight (local) | `trains_on_inputs=False`, `zero_retention=True` |
| **Ollama** | `second` (cross-family local second opinion) | `gemma3:4b` | Open-weight (local) | `trains_on_inputs=False`, `zero_retention=True` |
| **Ollama** | `fast` (local fast tasks) | `llama3.2:3b` | Open-weight (local) | `trains_on_inputs=False`, `zero_retention=True` |
| **Local** | Local audio transcription | `faster-whisper` (`small` int8) | Open-weight (local) | Local only (`zero_retention=True`) |
| **Local** | PII pseudonymization | Microsoft Presidio + spaCy (`en_core_web_md`, `fr_core_news_md`) | Open-weight (local) | Local only |

Providers whose free tiers train on inputs (`gemini`, `mistral`, `openrouter`) are marked `trains_on_inputs=True` in `verbatim/llm/providers.py` and are **never called with interview content**.

## 2. Calls and Tokens per Run (Estimate)

> **Estimate, not a measurement.** Prompt sizes come from the code and the Fournil transcripts; answer lengths are assumptions. Once `make demo-seed` has run with a real model, `python scripts/disclosure_stats.py data/demo_seed.db` prints the measured calls and tokens from the run log, and that table replaces this one.

**Headline:** processing one interview takes about **4–5 model calls and roughly 10,000 tokens** (range 6,000–15,000). The full Fournil workflow (8 interviews, 3 verdict rounds, next-steps planning) takes about **55 calls and roughly 100,000 tokens** (range 70,000–150,000). All of it runs on Groq's free tier or on local Ollama, so the cost is €0.00.

### One interview (Fournil size: about 1,600 words, about 2,200 tokens of transcript)

| Step | Model role (Groq default) | Calls | Input tokens per call | Output tokens per call |
|---|---|---:|---:|---:|
| Extract evidence cards | `strong` (`gpt-oss-120b`) | 1 (2 if the transcript exceeds one 2,500-token window) | ~3,600 | ~400–800 |
| Second opinion on borderline cards | `second` (`qwen3-32b`) | ~1–3 (one per card, capped at 20% of cards plus cards whose wording drifted) | ~1,000 | ~100 |
| Classify interviewer questions (coaching) | `fast` (`llama-3.1-8b-instant`) | 1 (batches of 20 questions) | ~950 | ~300 |
| Check missed follow-ups (coaching) | `fast` | 0–1 (batches of 10 candidates) | ~1,800 | ~200 |
| Label speakers | `fast` | 0 (only when the transcript has no speaker names) | ~800 | ~100 |
| **Total** | | **4–5** | | **≈ 10,000 tokens in + out** |

### Rest of the workflow

| Step | Model role | Calls | Tokens (in + out) |
|---|---|---:|---:|
| Verdict round, per hypothesis: narrative + "Steelman the No" | `strong` | 2 (up to 4 if a number fails the check and is retried once) | ~3,200–6,400 |
| Next-interview plan | `strong` | 1 | ~1,600 |
| Lint the next-interview script | `fast` | 1 | ~1,200 |
| Follow-up email draft, per interviewee | `fast` | 1 each | ~860 each |
| Hosted demo "live run" on one short extra transcript | all three roles | ~3 | ~3,000 |

### How the estimate was made

- **Input tokens** = prompt template + hypotheses + transcript text, divided by 4 characters per token. That is the same rule the rate-limit scheduler uses (`verbatim/llm/scheduler.py`). Template sizes are the files in `backend/verbatim/llm/prompts/`. Transcript sizes are counted from `data/fournil/transcripts/*.vtt` (8,600–9,050 characters each).
- **Call counts** follow the code: one extraction call per 2,500-token window (`verbatim/evidence/extract.py`), one second-opinion call per selected card (`verbatim/evidence/second_opinion.py`), and the coaching batch sizes (`verbatim/coaching/`).
- **Output tokens** are assumptions based on the JSON each prompt asks for. They are the least certain part.
- **Not included:** hidden "reasoning" tokens. `gpt-oss-120b` and `qwen3-32b` can think before answering, and Groq counts that as output, so real totals may be higher. Cached calls (identical prompt and model) cost 0 tokens, so re-running or browsing the seeded demo costs nothing.

## 3. Build-Time AI Tools

- **AI-assisted building:** Claude Code (Anthropic) and Google Antigravity, used to write code, tests, and documentation.
- **LLM-drafted synthetic scripts:** The 8 Fournil bakery discovery interviews (`data/fournil/scripts/interview_01..08.md`, including French `interview_08.md`) and 3 extra transcripts (`data/fournil/extra/extra_1..3.vtt`) were drafted with LLM assistance and verified against planted ground truth (`data/fournil/ground_truth.yaml`).
- **TTS audio dataset generation:** `scripts/tts_render.py` speaks each script turn with a real TTS engine (Kokoro-82M if installed, else Windows SAPI, else espeak-ng) and encodes `data/fournil/audio/interview_01..07.mp3` with ffmpeg. The committed files were rendered with Windows SAPI (David / Zira voices). `interview_08` (French) is only rendered where a French voice is installed.
