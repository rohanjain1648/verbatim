# Devpost Submission — Verbatim

> Ready to copy-paste into the [HETIC AI Agents for Founders Challenge 2026](https://ai-agents-founders-hetic-26.devpost.com/) Devpost form. Replace the bracketed `[ADD ...]` links before submitting.

---

## Project Name
Verbatim

## Elevator Pitch (190 / 200 characters)
Stop mistaking compliments for validation. Verbatim turns customer interviews into quote-verified evidence—scoring strength in code and gating verdicts behind blind founder checks, at €0.00.

## Cover Image
Upload: `docs/cover.png` (`1344 × 756`, 16:9 archival Evidence Dossier banner)

---

## About the Project (Devpost Story — Paste Directly Below)

### Inspiration
Every founder is told to "talk to customers," yet early-stage discovery fails for a predictable reason: **the Compliment Trap**. Friends, warm introductions, and polite prospects say *"I love the idea, €30/month sounds reasonable in theory,"* and generic AI meeting summarizers count that polite praise as market validation. Worse, standard LLM note-takers mix the interviewer's leading questions with customer answers, paraphrase away nuance, and invent percentages like *"80% of interviewees showed strong interest."*

Inspired by Rob Fitzpatrick's *The Mom Test*, we built **Verbatim** around a single conviction: **an AI agent for founders should protect critical thinking, not replace it.** Instead of asking an LLM to tell a founder whether their startup idea is good, Verbatim strictly separates three jobs:
1. **High-volume reading** — handled by free/open-weight LLMs (extracting candidate quotes, linting scripts, drafting bounded prose).
2. **Evidence math & verdicts** — computed deterministically in Python (strength weights, distinct strong interviewees, verdicts, and behavioral bias notes).
3. **Strategic judgment** — kept firmly with the human founder through server-enforced checkpoints.

### What it does
Verbatim turns raw customer-discovery transcripts (`.vtt`, `.srt`, `.txt`, pasted text) or audio recordings (`.mp3`, `.wav`, `.m4a`, `.ogg`, `.webm`) into an auditable **Evidence Dossier**:

- **Hypothesis Pre-Registration & Automatic Locking:** Founders pre-register 1–7 falsifiable hypotheses (`H1`–`H7`) with a required strong-interviewee threshold `k`, falsification criteria, and prior confidence. An advisory Mom Test linter flags vague segments or double claims without auto-applying edits. Once the first interview finishes, hypotheses lock automatically; later edits are versioned and surfaced as goalpost moves.
- **Consent Gate & Local PII Pseudonymization:** Interviews cannot be processed without explicit consent (`422`). Before any model sees a single word, **Microsoft Presidio + spaCy** (`en_core_web_md`, `fr_core_news_md`) and custom French phone/address recognizers replace real names, phones (`06...`, `+33`), emails, IBANs, credit cards, and founder-defined `known_terms` with stable local placeholders (`[PERSON_1]`, `[NAME_1]`). If speakers are unlabelled, a LangGraph interrupt pauses for a 10-turn **Speaker Check**.
- **Quote-Verified Evidence Board & Cross-Family Second Opinion:** Every extracted quote is verified verbatim against interviewee turns (`ground_quote` exact match + `rapidfuzz` ≥ 90 span alignment; interviewer words are never allowed as evidence) and graded on a 6-level Mom Test ladder—from **`L0` Compliment (`0.0`)** and **`L1` Hypothetical (`0.5`)** up to **`L4` Specific past behaviour (`4.0`)** and **`L5` Commitment / money (`5.0`)**. Borderline `L2/L3` or low-confidence cards are re-graded by a **different model family** (`qwen` vs. `gpt-oss`/`llama`); disagreements raise a `Needs your eye` badge instead of averaging scores. French quotes remain in French as primary evidence, with optional translations explicitly labelled `Machine translation (not evidence)`.
- **One-by-One Review, Coaching & Challenge a Card:** Founders accept, reject (with a mandatory written reason), or re-tag cards individually—there is intentionally **no bulk-accept endpoint**. Both model and founder grades are preserved side by side. Founders can also dispute a card via **Challenge a Card** (±5 turns of context); the agent revises the grade only if a verbatim interviewee quote supports the change. Per-interview **Coaching** tracks interviewer talk ratio, leading/hypothetical/pitching questions, and missed follow-ups.
- **Blind Verdict → Reveal → Steelman the No → Bias Mirror:** On the Verdict screen, the server **withholds the agent's computed verdict** until the founder locks in a blind verdict and confidence. Once locked, Verbatim freezes the snapshot, reveals the deterministic verdict (`Supported`, `Contradicted`, `Mixed`, or `Not enough evidence`), checks every number in the LLM narrative against computed facts, surfaces non-accusatory **Bias Mirror** observations (ending with `— worth a second look.`), and blocks a final `Supported` verdict (`422`) until the founder writes an answer to **Steelman the No**.
- **Decisions with Tripwires, Customer Language Bank & Approval Queue:** Founders record a decision (`persevere`, `pivot`, `test_more`, or `kill`) with up to 3 structured **Tripwires** that automatically reopen the decision if a future interview yields matching evidence. Next-interview scripts pass through the question linter, follow-up email drafts wait in an approval queue for `.eml` / `mailto:` export (zero automated email sending anywhere in the codebase), and shared Markdown/HTML reports run a **PII leak check** (`find_pii`) before export.

### How we built it
- **Backend (`Python 3.12`, `FastAPI`, `SQLModel/SQLite`):** Clean separation between domain logic (`verbatim/evidence/`, `verbatim/judgment/`, `verbatim/coaching/`, `verbatim/planning/`, `verbatim/privacy/`, `verbatim/report/`) and API routes (`verbatim/api/`).
- **Three Checkpointed LangGraph Workflows (`langgraph` + `SqliteSaver`):**
  1. `interview_graph` (`parse` → `assign_roles` → `pseudonymize` → optional `speaker_check` interrupt → `extract` → `second_opinion` → `persist` → 4 ordered post-process hooks: lock hypotheses, run coaching, refresh new-evidence badges, check tripwires).
  2. `round_graph` (`await_blind` interrupt → `snapshot` → `narrate` → `await_final` interrupt).
  3. `next_steps_graph` (`plan` → `draft` → `create_actions` → `await_approval` interrupt).
- **Privacy-Safe, €0.00 LLM Layer (`openai` SDK + custom scheduler & cache):** Routes to **Groq free tier** (`openai/gpt-oss-120b`, `qwen/qwen3-32b`, `llama-3.1-8b-instant`, `whisper-large-v3-turbo`) first, falling back to local **Ollama** (`qwen3:8b`, `gemma3:4b`, `llama3.2:3b`) and local **`faster-whisper`** + **`ffmpeg`**. Providers that train on inputs (`gemini`, `mistral`, `openrouter`) are marked `trains_on_inputs=True` and blocked from interview content in code. A token-bucket rate-limit scheduler reads Groq headers, and a SHA-256 SQLite cache avoids redundant calls.
- **Editorial Frontend (`Next.js 15` App Router, `TypeScript`, `Tailwind CSS`):** Designed as a calm archival "Evidence Dossier" (never a chatbot), with WCAG 2.2 AA accessibility (icons + text for stance, keyboard navigation, `prefers-reduced-motion`), SSE pipeline progress, live `€0.00` cost meter, and screen-level thinking-time telemetry.
- **Hosted Sandbox & Local Deployment:** Deployed with `VERBATIM_MODE=hosted` (per-browser UUID4 SQLite sandboxes copied from the 8-interview bilingual *Fournil* bakery dataset, 24h TTL cleanup, 1 free live run + memory-only BYO Groq key support) and packaged locally via `docker-compose.yml` + `scripts/airplane_check.py`.

### Challenges we ran into
1. **Eliminating quote paraphrasing and typography drift:** LLMs naturally straighten curly quotes, insert ellipses, or merge clauses across turns. We built `ground_quote` to normalize typography while keeping an exact character-index map back to the raw transcript, rejecting any quote that fails exact or `rapidfuzz >= 90` alignment—or originates from an interviewer turn.
2. **Preventing LLM number hallucinations in narratives:** Even when given computed totals, models occasionally invent counts or percentages. We built `check_numbers` to validate every numeric token in generated narratives and Steelman arguments against `allowed_numbers(facts)` plus numbers quoted verbatim by customers, triggering one targeted correction pass before falling back to a pure-Python template.
3. **Enforcing cognitive checkpoints at the API layer, not just in the UI:** Making the Blind Verdict and Steelman gates genuine meant designing the FastAPI endpoints and LangGraph interrupts so agent fields are completely omitted from `GET /api/rounds/{rid}` before the blind call, snapshots freeze at `snapshot_at` against post-reveal card edits, and `POST /api/rounds/{rid}/final` refuses `Supported` with HTTP `422` when `steelman_response` is empty.
4. **Redacting bilingual (EN/FR) PII without breaking domain terms:** Keeping real names and French phone numbers out of LLM calls while preserving product names like `Excel` or `Hiboutik` required pairing Presidio + spaCy (`en_core_web_md`, `fr_core_news_md`) with custom French regex recognizers and whole-transcript cross-turn identity propagation so a name detected once is redacted everywhere.
5. **Handling free-tier rate limits and strict offline guarantees:** Designing a single client that seamlessly respects Groq rate-limit headers, retries with backoff, never leaks interview data to training providers, redacts visitor BYO keys from all logs, and runs 100% offline with Ollama + `faster-whisper` (`VERBATIM_OFFLINE=1`).

### Accomplishments that we're proud of
- **Zero fabricated quotes by construction:** Every single evidence card and every `revised` challenge citation is deterministically grounded to an interviewee's exact turn and character span (`ground_quote`).
- **10 explicit Human Judgment Checkpoints ("Critical Thinking by Design"):** From pre-registration locking and one-by-one card review to Blind Verdicts, Steelman the No, exact-fraction Bias Mirror observations, structured Tripwires, and PII-checked exports—documented in `docs/HUMAN_JUDGMENT.md`.
- **€0.00 runtime cost and true Airplane Mode:** Works on free tiers or completely offline on local open-weight models (`make airplane-check` refuses all non-loopback network connections).
- **Realistic bilingual benchmark (`Fournil`):** Eight 10–15 minute synthetic bakery discovery interviews (`7 EN`, `1 FR` + 3 live-run extras + spoken TTS audio) engineered with planted ground truth (`H1: Supported`, `H2: Not enough evidence` Compliment Trap with friend skew, `H3: Contradicted`, plus leading questions, pitches, and missed follow-ups).
- **Production-grade verification & accessibility:** Comprehensive automated backend tests (`pytest` + `ruff`), frontend component tests (`Vitest` + Testing Library), a Playwright end-to-end test covering the entire Compliment Trap flow, and automated WCAG 2.2 AA accessibility scans (`@axe-core/playwright`).

### What we learned
- **Friction can be a feature:** Hiding the AI's verdict until a founder commits to a blind call—and requiring a written rebuttal to *Steelman the No*—fundamentally changes how founders interact with research, turning passive reading into active critical thinking.
- **Keep math and policy in code, prose in LLMs:** Narrowing the LLM's job to bounded extraction and grounded prose makes the system dramatically easier to test, audit, and run reliably on smaller open-weight models.
- **Bias hides in review patterns, not just transcripts:** Looking at *who* is cheering (`friends_supporters`), *which* cards get rejected (`asymmetric_acceptance`), and *whether* hypotheses changed after locking (`goalpost_moved`) surfaces confirmation bias calmly without lecturing the user.
- **Language fidelity matters:** Treating original-language French quotes as primary evidence and clearly marking machine translations prevents subtle cultural flattening.

### What's next for Verbatim
- **Live Benchmark & Time-Saved Study Publication:** Run and publish measured profile comparisons (`groq`, `local` 8B/4B) into `evals/results/FRUGALITY.md` via `make eval`, and run our planned between-subjects student/founder study (`docs/study/PROTOCOL.md`, `docs/TIME_SAVED.md`) combining manual spreadsheet timing with Verbatim's live `/api/projects/{pid}/thinking-time` telemetry.
- **Full French UI Localization:** Extend our bilingual French/English pipeline and French PII recognizers to a complete French interface alongside English.
- **Multi-Founder Blind Rounds:** Let co-founders independently lock in blind verdicts before revealing the deterministic agent verdict and each other's calls—turning discovery reviews into structured team debates.
- **Longitudinal Discovery Sprints:** Track how customer objections, language bank phrases, and tripwires evolve across multiple product iterations while preserving strict local-only PII isolation.

### Human Judgment, Responsible AI & Evaluation Deliverables
- **Human Judgment by Design (`docs/HUMAN_JUDGMENT.md`):** Complete 10-checkpoint table detailing what the agent does, what the human decides, and why each decision stays human.
- **Responsible AI & Privacy (`docs/RESPONSIBLE_AI.md`):** Synthetic-only demo data, consent gate, local Presidio + spaCy pseudonymization, `standard` vs. `sensitive` privacy modes, immediate audio deletion, cultural/linguistic limitations, and PII-checked report exports.
- **AI Disclosure & Reuse (`docs/AI_DISCLOSURE.md`, `docs/REUSE.md`):** Full inventory of runtime free-tier/open-weight models, `trains_on_inputs` policies, `scripts/disclosure_stats.py` integration, build-time AI tools (Claude Code, Google Antigravity, LLM-drafted synthetic scripts, TTS rendering), and declared conceptual reuse.
- **Evaluation & Time-Saved Protocol (`evals/run_eval.py`, `docs/TIME_SAVED.md`, `docs/study/PROTOCOL.md`):** Grounding is enforced by construction (`ground_quote`). Full benchmark runs (`make eval PROFILE=groq` or `local`) and the between-subjects study (`docs/study/results.csv`) are ready to execute—no unmeasured figures are claimed here.

### Résumé en français
**Verbatim** est un agent de découverte client (*Customer Discovery* / *The Mom Test*) open-weight et gratuit (`0,00 €`) qui sépare strictement la lecture par IA, le calcul déterministe en Python et le jugement stratégique du fondateur. Avant tout appel au modèle, les entretiens (anglais et français) sont pseudonymisés localement avec Presidio et spaCy (`[PERSON_1]`, numéros français `06...`/`+33`), et aucun fournisseur entraînant ses modèles sur les données n'est appelé. Chaque citation est vérifiée mot à mot (`ground_quote`) et graduée de `L0` (Compliment) à `L5` (Engagement financier). Des garde-fous imposés par le serveur — **verdict à l'aveugle**, **Steelman the No**, **miroir de biais**, **décisions avec déclencheurs (tripwires)** et **file d'approbation sans envoi automatique** — protègent le fondateur contre le biais de confirmation.

---

## Built With (Devpost Tags)
python, fastapi, langgraph, sqlmodel, sqlite, presidio, spacy, rapidfuzz, faster-whisper, ffmpeg, groq, ollama, nextjs, typescript, tailwindcss, vitest, playwright, docker

Inspired by Rob Fitzpatrick's *The Mom Test*, we built **Verbatim** around a single conviction: **an AI agent for founders should protect critical thinking, not replace it.** Instead of asking an LLM to tell a founder whether their startup idea is good, Verbatim strictly separates three jobs:
1. **High-volume reading** — handled by free/open-weight LLMs (extracting candidate quotes, linting scripts, drafting bounded prose).
2. **Evidence math & verdicts** — computed deterministically in Python (strength weights, distinct strong interviewees, verdicts, and behavioral bias notes).
3. **Strategic judgment** — kept firmly with the human founder through server-enforced checkpoints.

### What it does
Verbatim turns raw customer-discovery transcripts (`.vtt`, `.srt`, `.txt`, pasted text) or audio recordings (`.mp3`, `.wav`, `.m4a`, `.ogg`, `.webm`) into an auditable **Evidence Dossier**:

- **Hypothesis Pre-Registration & Automatic Locking:** Founders pre-register 1–7 falsifiable hypotheses (`H1`–`H7`) with a required strong-interviewee threshold `k`, falsification criteria, and prior confidence. An advisory Mom Test linter flags vague segments or double claims without auto-applying edits. Once the first interview finishes, hypotheses lock automatically; later edits are versioned and surfaced as goalpost moves.
- **Consent Gate & Local PII Pseudonymization:** Interviews cannot be processed without explicit consent (`422`). Before any model sees a single word, **Microsoft Presidio + spaCy** (`en_core_web_md`, `fr_core_news_md`) and custom French phone/address recognizers replace real names, phones (`06...`, `+33`), emails, IBANs, credit cards, and founder-defined `known_terms` with stable local placeholders (`[PERSON_1]`, `[NAME_1]`). If speakers are unlabelled, a LangGraph interrupt pauses for a 10-turn **Speaker Check**.
- **Quote-Verified Evidence Board & Cross-Family Second Opinion:** Every extracted quote is verified verbatim against interviewee turns (`ground_quote` exact match + `rapidfuzz` ≥ 90 span alignment; interviewer words are never allowed as evidence) and graded on a 6-level Mom Test ladder—from **`L0` Compliment (`0.0`)** and **`L1` Hypothetical (`0.5`)** up to **`L4` Specific past behaviour (`4.0`)** and **`L5` Commitment / money (`5.0`)**. Borderline `L2/L3` or low-confidence cards are re-graded by a **different model family** (`qwen` vs. `gpt-oss`/`llama`); disagreements raise a `Needs your eye` badge instead of averaging scores. French quotes remain in French as primary evidence, with optional translations explicitly labelled `Machine translation (not evidence)`.
- **One-by-One Review, Coaching & Challenge a Card:** Founders accept, reject (with a mandatory written reason), or re-tag cards individually—there is intentionally **no bulk-accept endpoint**. Both model and founder grades are preserved side by side. Founders can also dispute a card via **Challenge a Card** (±5 turns of context); the agent revises the grade only if a verbatim interviewee quote supports the change. Per-interview **Coaching** tracks interviewer talk ratio, leading/hypothetical/pitching questions, and missed follow-ups.
- **Blind Verdict → Reveal → Steelman the No → Bias Mirror:** On the Verdict screen, the server **withholds the agent's computed verdict** until the founder locks in a blind verdict and confidence. Once locked, Verbatim freezes the snapshot, reveals the deterministic verdict (`Supported`, `Contradicted`, `Mixed`, or `Not enough evidence`), checks every number in the LLM narrative against computed facts, surfaces non-accusatory **Bias Mirror** observations (ending with `— worth a second look.`), and blocks a final `Supported` verdict (`422`) until the founder writes an answer to **Steelman the No**.
- **Decisions with Tripwires, Customer Language Bank & Approval Queue:** Founders record a decision (`persevere`, `pivot`, `test_more`, or `kill`) with up to 3 structured **Tripwires** that automatically reopen the decision if a future interview yields matching evidence. Next-interview scripts pass through the question linter, follow-up email drafts wait in an approval queue for `.eml` / `mailto:` export (zero automated email sending anywhere in the codebase), and shared Markdown/HTML reports run a **PII leak check** (`find_pii`) before export.

### How we built it
- **Backend (`Python 3.12`, `FastAPI`, `SQLModel/SQLite`):** Clean separation between domain logic (`verbatim/evidence/`, `verbatim/judgment/`, `verbatim/coaching/`, `verbatim/planning/`, `verbatim/privacy/`, `verbatim/report/`) and API routes (`verbatim/api/`).
- **Three Checkpointed LangGraph Workflows (`langgraph` + `SqliteSaver`):**
  1. `interview_graph` (`parse` → `assign_roles` → `pseudonymize` → optional `speaker_check` interrupt → `extract` → `second_opinion` → `persist` → 4 ordered post-process hooks: lock hypotheses, run coaching, refresh new-evidence badges, check tripwires).
  2. `round_graph` (`await_blind` interrupt → `snapshot` → `narrate` → `await_final` interrupt).
  3. `next_steps_graph` (`plan` → `draft` → `create_actions` → `await_approval` interrupt).
- **Privacy-Safe, €0.00 LLM Layer (`openai` SDK + custom scheduler & cache):** Routes to **Groq free tier** (`openai/gpt-oss-120b`, `qwen/qwen3-32b`, `llama-3.1-8b-instant`, `whisper-large-v3-turbo`) first, falling back to local **Ollama** (`qwen3:8b`, `gemma3:4b`, `llama3.2:3b`) and local **`faster-whisper`** + **`ffmpeg`**. Providers that train on inputs (`gemini`, `mistral`, `openrouter`) are marked `trains_on_inputs=True` and blocked from interview content in code. A token-bucket rate-limit scheduler reads Groq headers, and a SHA-256 SQLite cache avoids redundant calls.
- **Editorial Frontend (`Next.js 15` App Router, `TypeScript`, `Tailwind CSS`):** Designed as a calm archival "Evidence Dossier" (never a chatbot), with WCAG 2.2 AA accessibility (icons + text for stance, keyboard navigation, `prefers-reduced-motion`), SSE pipeline progress, live `€0.00` cost meter, and screen-level thinking-time telemetry.
- **Hosted Sandbox & Local Deployment:** Deployed with `VERBATIM_MODE=hosted` (per-browser UUID4 SQLite sandboxes copied from the 8-interview bilingual *Fournil* bakery dataset, 24h TTL cleanup, 1 free live run + memory-only BYO Groq key support) and packaged locally via `docker-compose.yml` + `scripts/airplane_check.py`.

### Challenges we ran into
1. **Eliminating quote paraphrasing and typography drift:** LLMs naturally straighten curly quotes, insert ellipses, or merge clauses across turns. We built `ground_quote` to normalize typography while keeping an exact character-index map back to the raw transcript, rejecting any quote that fails exact or `rapidfuzz >= 90` alignment—or originates from an interviewer turn.
2. **Preventing LLM number hallucinations in narratives:** Even when given computed totals, models occasionally invent counts or percentages. We built `check_numbers` to validate every numeric token in generated narratives and Steelman arguments against `allowed_numbers(facts)` plus numbers quoted verbatim by customers, triggering one targeted correction pass before falling back to a pure-Python template.
3. **Enforcing cognitive checkpoints at the API layer, not just in the UI:** Making the Blind Verdict and Steelman gates genuine meant designing the FastAPI endpoints and LangGraph interrupts so agent fields are completely omitted from `GET /api/rounds/{rid}` before the blind call, snapshots freeze at `snapshot_at` against post-reveal card edits, and `POST /api/rounds/{rid}/final` refuses `Supported` with HTTP `422` when `steelman_response` is empty.
4. **Redacting bilingual (EN/FR) PII without breaking domain terms:** Keeping real names and French phone numbers out of LLM calls while preserving product names like `Excel` or `Hiboutik` required pairing Presidio + spaCy (`en_core_web_md`, `fr_core_news_md`) with custom French regex recognizers and whole-transcript cross-turn identity propagation so a name detected once is redacted everywhere.
5. **Handling free-tier rate limits and strict offline guarantees:** Designing a single client that seamlessly respects Groq rate-limit headers, retries with backoff, never leaks interview data to training providers, redacts visitor BYO keys from all logs, and runs 100% offline with Ollama + `faster-whisper` (`VERBATIM_OFFLINE=1`).

### Accomplishments that we're proud of
- **Zero fabricated quotes by construction:** Every single evidence card and every `revised` challenge citation is deterministically grounded to an interviewee's exact turn and character span (`ground_quote`).
- **10 explicit Human Judgment Checkpoints ("Critical Thinking by Design"):** From pre-registration locking and one-by-one card review to Blind Verdicts, Steelman the No, exact-fraction Bias Mirror observations, structured Tripwires, and PII-checked exports—documented in `docs/HUMAN_JUDGMENT.md`.
- **€0.00 runtime cost and true Airplane Mode:** Works on free tiers or completely offline on local open-weight models (`make airplane-check` refuses all non-loopback network connections).
- **Realistic bilingual benchmark (`Fournil`):** Eight 10–15 minute synthetic bakery discovery interviews (`7 EN`, `1 FR` + 3 live-run extras + spoken TTS audio) engineered with planted ground truth (`H1: Supported`, `H2: Not enough evidence` Compliment Trap with friend skew, `H3: Contradicted`, plus leading questions, pitches, and missed follow-ups).
- **Production-grade verification & accessibility:** Comprehensive automated backend tests (`pytest` + `ruff`), frontend component tests (`Vitest` + Testing Library), a Playwright end-to-end test covering the entire Compliment Trap flow, and automated WCAG 2.2 AA accessibility scans (`@axe-core/playwright`).

### What we learned
- **Friction can be a feature:** Hiding the AI's verdict until a founder commits to a blind call—and requiring a written rebuttal to *Steelman the No*—fundamentally changes how founders interact with research, turning passive reading into active critical thinking.
- **Keep math and policy in code, prose in LLMs:** Narrowing the LLM's job to bounded extraction and grounded prose makes the system dramatically easier to test, audit, and run reliably on smaller open-weight models.
- **Bias hides in review patterns, not just transcripts:** Looking at *who* is cheering (`friends_supporters`), *which* cards get rejected (`asymmetric_acceptance`), and *whether* hypotheses changed after locking (`goalpost_moved`) surfaces confirmation bias calmly without lecturing the user.
- **Language fidelity matters:** Treating original-language French quotes as primary evidence and clearly marking machine translations prevents subtle cultural flattening.

### What's next for Verbatim
- **Live Benchmark & Time-Saved Study Publication:** Run and publish measured profile comparisons (`groq`, `local` 8B/4B) into `evals/results/FRUGALITY.md` via `make eval`, and run our planned between-subjects student/founder study (`docs/study/PROTOCOL.md`, `docs/TIME_SAVED.md`) combining manual spreadsheet timing with Verbatim's live `/api/projects/{pid}/thinking-time` telemetry.
- **Full French UI Localization:** Extend our bilingual French/English pipeline and French PII recognizers to a complete French interface alongside English.
- **Multi-Founder Blind Rounds:** Let co-founders independently lock in blind verdicts before revealing the deterministic agent verdict and each other's calls—turning discovery reviews into structured team debates.
- **Longitudinal Discovery Sprints:** Track how customer objections, language bank phrases, and tripwires evolve across multiple product iterations while preserving strict local-only PII isolation.

### Human Judgment, Responsible AI & Evaluation Deliverables
- **Human Judgment by Design (`docs/HUMAN_JUDGMENT.md`):** Complete 10-checkpoint table detailing what the agent does, what the human decides, and why each decision stays human.
- **Responsible AI & Privacy (`docs/RESPONSIBLE_AI.md`):** Synthetic-only demo data, consent gate, local Presidio + spaCy pseudonymization, `standard` vs. `sensitive` privacy modes, immediate audio deletion, cultural/linguistic limitations, and PII-checked report exports.
- **AI Disclosure & Reuse (`docs/AI_DISCLOSURE.md`, `docs/REUSE.md`):** Full inventory of runtime free-tier/open-weight models, `trains_on_inputs` policies, `scripts/disclosure_stats.py` integration, build-time AI tools (Claude Code, Google Antigravity, LLM-drafted synthetic scripts, TTS rendering), and declared conceptual reuse.
- **Evaluation & Time-Saved Protocol (`evals/run_eval.py`, `docs/TIME_SAVED.md`, `docs/study/PROTOCOL.md`):** Grounding is enforced by construction (`ground_quote`). Full benchmark runs (`make eval PROFILE=groq` or `local`) and the between-subjects study (`docs/study/results.csv`) are ready to execute—no unmeasured figures are claimed here.

### Résumé en français
**Verbatim** est un agent de découverte client (*Customer Discovery* / *The Mom Test*) open-weight et gratuit (`0,00 €`) qui sépare strictement la lecture par IA, le calcul déterministe en Python et le jugement stratégique du fondateur. Avant tout appel au modèle, les entretiens (anglais et français) sont pseudonymisés localement avec Presidio et spaCy (`[PERSON_1]`, numéros français `06...`/`+33`), et aucun fournisseur entraînant ses modèles sur les données n'est appelé. Chaque citation est vérifiée mot à mot (`ground_quote`) et graduée de `L0` (Compliment) à `L5` (Engagement financier). Des garde-fous imposés par le serveur — **verdict à l'aveugle**, **Steelman the No**, **miroir de biais**, **décisions avec déclencheurs (tripwires)** et **file d'approbation sans envoi automatique** — protègent le fondateur contre le biais de confirmation.

## Try It Out Links (Paste into Devpost "Try it out" Section)
- **Hosted Demo (No Signup Required):** `[ADD VERCEL DEMO URL]`
- **Hosted Backend API (HF Space):** `[ADD HUGGING FACE SPACE URL]`
- **Public GitHub Repository:** `[ADD GITHUB REPO URL]`
- **Demo Video (YouTube, ≤ 3:00):** `[ADD YOUTUBE VIDEO URL]`

## Pre-Submission Checklist (Spec §10)
- [ ] Team has **2–4 enrolled higher-ed students** listed on Devpost.
- [ ] Cover image uploaded (`docs/cover.png`) + UI screenshots / `docs/architecture.png` added to the Devpost gallery.
- [ ] YouTube demo video uploaded (≤ 3:00, following `docs/VIDEO_SCRIPT.md`).
- [ ] Hosted Vercel + Hugging Face Space demo URLs live and tested (`PLAYWRIGHT_BASE_URL=<url> npx playwright test e2e/compliment-trap.spec.ts`).
- [ ] Public GitHub repo verified clean of secrets (`git log -p` has no `gsk_` keys).
- [ ] Optional before final deadline (2026-12-18 17:00 Paris): run `make eval PROFILE=groq` + `make demo-seed` + `python scripts/disclosure_stats.py data/demo_seed.db` and update `evals/results/FRUGALITY.md`, `docs/AI_DISCLOSURE.md`, and `docs/DEVPOST.md` with your live measured numbers.
