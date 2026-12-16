# Responsible AI, Privacy, and Failure Analysis

## 1. Data Used & Consent

- **Synthetic demonstration dataset:** All 8 interviews in `data/fournil/` (`interview_01..08`, plus `extra_1..3`) are 100% synthetic French-bakery discovery conversations created specifically for Verbatim. No real interviewees or proprietary business data appear in the repository or hosted demo.
- **Explicit consent gate:** Both the API (`POST /api/projects/{pid}/interviews` and `/paste`) and the UI (`ConsentGate.tsx`) reject any interview where `consent` is false (`422 "Consent is required"`), and provide a one-click copyable consent line for live interviews.

## 2. PII Pseudonymization & Privacy Modes

- **Local Presidio + spaCy pseudonymization (`verbatim/privacy/pseudonymize.py`):** Before any model call, `PERSON`, `EMAIL_ADDRESS`, `PHONE_NUMBER` (including French `06 12 34 56 78` / `+33` formats), `IBAN_CODE`, `CREDIT_CARD`, street addresses, and founder-supplied `known_terms` (interviewee name, company) are replaced with stable placeholders (`[PERSON_1]`, `[NAME_1]`, `[PHONE_1]`).
- **Local-only re-identification:** The placeholder-to-original table (`PiiMap`) stays in SQLite and is never sent to an LLM or included in shared reports.
- **Provider routing (`verbatim/llm/providers.py`):**
  - Providers that train on user inputs (`gemini`, `mistral`, `openrouter`) are flagged `trains_on_inputs=True` and are **never** included in `allowed_chain(..., content="interview")`.
  - **Standard mode:** Routes to Groq (`trains_on_inputs=False`), falling back to local Ollama.
  - **Sensitive mode:** Routes exclusively to local Ollama (`zero_retention=True`), unless `groq_zdr_confirmed=True` is explicitly configured by an enterprise operator (and never inherited by bring-your-own visitor keys).
  - **Airplane mode (`VERBATIM_OFFLINE=1`):** Routes exclusively to local Ollama and `faster-whisper`, verified by `scripts/airplane_check.py`.
- **Audio retention:** Uploaded audio is deleted immediately after transcription (`finalize_audio`, recording `Interview.audio_deleted_at`) unless `VERBATIM_KEEP_AUDIO=true`.
- **Report PII gate:** Exporting a shared report runs `find_pii` over the rendered Markdown/HTML (scanning both Presidio entities and every `PiiMap` original term) and blocks the export with HTTP `409` if any personal data is detected.

## 3. Known Limitations & Cultural / Linguistic Biases

1. **Politeness norms & the Compliment Trap:** Interviewees—especially friends, family, or warm intros—frequently offer enthusiastic praise ("I love the idea", "sounds reasonable in theory"). Verbatim grades these at `L0` (Compliment) or `L1` (Hypothetical) with weights `0.0` and `0.5`, and flags `friends_supporters` in the Bias Mirror when over half of a hypothesis's supporters are friends or family.
2. **French understatement & cross-language nuance:** French interviewees (`interview_08`) often express severe operational pain through understated phrasing (*"c'est pénible"*, *"à l'œil"*). Verbatim keeps quotes in their original language as the sole evidence and labels any English helper text as `Machine translation (not evidence)`.
3. **Accents, bakehouse background noise, and TTS artefacts:** Whisper transcription on noisy audio can alter numbers or punctuation ("40 euros" vs. "forty euros"). Quote verification normalises typography and uses `rapidfuzz` alignment (`fuzzy_min=90`), flagging fuzzy matches for a cross-family second opinion.

## 4. Failure Cases to Watch in Evaluation

Measured rates will be reported from `evals/results/` once the harness has run on real models; none are claimed here yet.

- **Paraphrased or merged quotes:** smaller models may paraphrase a clause or merge sentences across a turn. `ground_quote` rejects any draft it cannot find verbatim, and the eval reports that rejected-draft rate.
- **Borderline `L3` vs. `L4` grading:** recurring routines with a concrete number sit between *Current workaround* and *Specific past behaviour*. `L2/L3` border cards go to a second model family and disagreements are flagged `needs_eye` rather than averaged.

