# Verbatim — Customer Discovery Evidence Dossier

> **Zero fabricated quotes · Zero LLM numbers · Blind founder checkpoints · €0.00 runtime cost (Groq free tier + local Ollama).**

**Live demo:** https://verbatim-khaki-seven.vercel.app · **Code:** https://github.com/rohanjain1648/verbatim


**Verbatim** is an open-weight, privacy-first customer-discovery agent built around Rob Fitzpatrick's *The Mom Test*. It turns raw customer interviews (transcripts or audio) into quote-verified, strength-graded evidence cards (`L0` Compliment → `L5` Commitment), then guides founders through server-enforced cognitive checkpoints (**Blind Verdict**, **Steelman the No**, **Bias Mirror**, **Decisions with Tripwires**, and an **Approval Queue**).

---

## Table of Contents

1. [Why Verbatim Exists (The Compliment Trap)](#1-why-verbatim-exists-the-compliment-trap)
2. [Core Principles & Invariants](#2-core-principles--invariants)
3. [System Architecture & Data Flow](#3-system-architecture--data-flow)
4. [The Evidence Ladder & Deterministic Verdict Math](#4-the-evidence-ladder--deterministic-verdict-math)
5. [Human Checkpoints & The Bias Mirror](#5-human-checkpoints--the-bias-mirror)
6. [Privacy, Pseudonymization & Provider Routing](#6-privacy-pseudonymization--provider-routing)
7. [Quickstart (Docker, Local Python/Node, Hosted Sandbox, Airplane Mode)](#7-quickstart-docker-local-pythonnode-hosted-sandbox-airplane-mode)
8. [Configuration & Thresholds Reference](#8-configuration--thresholds-reference)
9. [REST & SSE API Reference](#9-rest--sse-api-reference)
10. [The Fournil Benchmark Dataset & Evaluation Harness](#10-the-fournil-benchmark-dataset--evaluation-harness)
11. [Repository Structure](#11-repository-structure)
12. [Testing & Verification](#12-testing--verification)
13. [Submission & Governance Documents](#13-submission--governance-documents)
14. [Résumé en français](#14-résumé-en-français)

---

## 1. Why Verbatim Exists (The Compliment Trap)

Early-stage founders rarely fail because they skip customer discovery—they fail because they ask leading questions (*"Wouldn't an automated forecast save you hours?"*), talk to friends and family who want to be supportive (*"I love the idea, €30/month sounds reasonable in theory"*), and feed those transcripts into generic AI note-takers that count polite praise as market validation.

Standard LLM summarizers make customer discovery worse in three ways:
1. **They flatten evidence strength:** A friend's compliment (`L0`) and a hypothetical promise (`L1`) get summarized alongside a customer who already pays €80/month for a workaround (`L5`).
2. **They hallucinate or paraphrase quotes and numbers:** Paraphrased quotes strip out hesitation, and LLM-invented percentages (*"80% of interviewees agreed"*) create false precision.
3. **They anchor the founder's judgment:** Showing an AI conclusion first causes the founder to rationalize around the summary instead of weighing the disconfirming evidence.

**Verbatim** fixes this by strictly separating responsibilities:
- **LLMs only read and write prose** (candidate quote extraction, speaker guessing on unlabelled text, question linting, second-opinion grading, and narrative/Steelman prose).
- **Deterministic Python computes every score, count, ratio, verdict, and bias note** (`compute_verdict`, `compute_bias_mirror`, `ground_quote`, `check_numbers`).
- **Human founders make every judgment call** through LangGraph interrupts and server-enforced gates.

---

## 2. Core Principles & Invariants

| Invariant | How Verbatim Enforces It in Code |
|---|---|
| **No fabricated quotes** | Every extracted quote (`verbatim/evidence/extract.py`) and every `revised` challenge citation (`verbatim/judgment/challenge.py`) must pass `ground_quote` (`verbatim/evidence/grounding.py`): exact substring match or `rapidfuzz.fuzz.partial_ratio_alignment >= 90` mapped back to the exact character span `[char_start, char_end]` of an **interviewee** turn. Interviewer words are rejected (`reason="interviewer_turn"`). |
| **No LLM numbers** | Every count, weight, percentage, and verdict shown in the UI is computed in Python (`verbatim/judgment/verdict.py`, `verbatim/judgment/bias_mirror.py`). When an LLM writes a verdict narrative (`verbatim/judgment/narrative.py`), `check_numbers` verifies every number in the prose against `allowed_numbers(facts)` plus numbers inside cited quotes; on failure it retries once naming the offending numbers, then falls back to `template_narrative(facts)`. |
| **No training on interview data** | Providers whose free tiers train on inputs (`gemini`, `mistral`, `openrouter`) are flagged `trains_on_inputs=True` in `verbatim/llm/providers.py` and are excluded by `allowed_chain(..., content="interview")` before any network call. |
| **Local PII pseudonymization** | Before any model call, Microsoft Presidio + spaCy (`en_core_web_md`, `fr_core_news_md`) and custom French phone/address recognizers replace names, emails, phones, IBANs, credit cards, and `known_terms` with stable placeholders (`[PERSON_1]`, `[NAME_1]`, `[PHONE_1]`). The `PiiMap` table never leaves SQLite. |
| **Original language is evidence** | French quotes (`interview_08`) remain in French on the Evidence Board and in the Customer Language Bank. On-demand translations (`POST /api/cards/{id}/translate`) are stored separately and always rendered under the fixed label `Machine translation (not evidence)`. |
| **No bulk review, no external sends** | There is no bulk-accept endpoint (`POST /api/cards/review-bulk` returns `404`), rejecting a card requires a written reason (`422`), and the codebase contains zero SMTP or email-sending code (`smtplib` / `gmail.send` are absent). All follow-up drafts and shared reports wait in an approval queue for local export. |
| **€0.00 runtime frugality** | Default chain uses Groq's free tier first, falling back to local open-weight models via Ollama, backed by a rate-limit-aware token-bucket scheduler (`verbatim/llm/scheduler.py`) and SHA-256 SQLite LLM response cache (`LlmCache`). The cost meter always displays `€0.00`. |

---

## 3. System Architecture & Data Flow

![Architecture overview](docs/architecture.png)

```mermaid
flowchart TD
    Upload["Upload VTT / SRT / TXT / Audio\n(Consent Gate required)"] --> Parse["Parse & Assign Speaker Roles\n(verbatim/ingest/transcript_parsers.py)"]
    Parse -->|Unlabelled speakers| InterruptSC[["LangGraph Interrupt:\nspeaker_check"]]
    InterruptSC --> Pseudo["Presidio + spaCy Pseudonymize\n([PERSON_1], PiiMap stays local)"]
    Parse -->|Clean 2-speaker match| Pseudo
    Pseudo --> Extract["Windowed Card Extraction (2500 tok)\n+ Verbatim ground_quote Filter"]
    Extract --> SecondOp["Cross-Family Second Opinion\n(Capped 20%, L2/L3 & conf < 0.6)"]
    SecondOp --> Persist["Persist Turns & EvidenceCards\n(verbatim/pipeline/service.py)"]
    Persist --> Hooks["Post-Process Hooks (in order):\n1. lock_project_hypotheses\n2. run_coaching\n3. refresh_new_evidence_badges\n4. check_tripwires"]
    Hooks --> Board["Evidence Board (Deciding First)\nOne-by-one Accept / Reject / Retag / Challenge"]
    Board --> Blind[["LangGraph Interrupt:\nawait_blind (Agent JSON withheld)"]]
    Blind --> Snapshot["Freeze Snapshot + Deterministic compute_verdict\n+ Number-Checked Narrative & Steelman + Bias Mirror"]
    Snapshot --> Final[["LangGraph Interrupt:\nawait_final (Steelman gate on Supported)"]]
    Final --> Decision["Decision + Structured Tripwires\n-> Next-Interview Plan & Approval-Gated Export"]
```

### Three LangGraph State Machines

1. **Per-Interview Pipeline Graph (`verbatim/pipeline/interview_graph.py`, thread `interview-{id}`):**
   - Nodes: `parse` → `assign_roles` → `pseudonymize` → (`label_speakers` → `speaker_check` interrupt, only when speakers are ambiguous) → `save_turns` → `extract` → `second_opinion` → `persist` → `post_process_hooks`.
   - Checkpointed with `SqliteSaver` (`data/checkpoints.db`). If any node fails, `Interview.status` becomes `"failed"` with the step reason in `Interview.error`, and `POST /api/interviews/{id}/retry` resumes from the last checkpoint while hitting `LlmCache` for completed calls.
2. **Verdict Round Graph (`verbatim/pipeline/round_graph.py`, thread `round-{id}`):**
   - Nodes: `await_blind` (interrupt) → `snapshot` → `narrate` → `await_final` (interrupt).
   - Freezes `agent_json` (model grades) and `with_edits_json` (founder edits) at `snapshot_at`. Card edits made after the reveal never mutate a frozen round (`GET /api/rounds/{rid}/since` lists post-snapshot edits).
3. **Next-Steps & Approval Graph (`verbatim/pipeline/next_steps_graph.py`, thread `next-steps-{pid}`):**
   - Nodes: `plan` → `draft` → `create_actions` → `await_approval` (interrupt).
   - Computes evidence gaps (`verbatim/planning/next_interview.py`), generates a next-interview script whose questions are passed through `classify_questions` to replace any leading/hypothetical phrasing, and queues pseudonymized follow-up email drafts (`Action(kind="email_draft", status="pending")`).

---

## 4. The Evidence Ladder & Deterministic Verdict Math

### 4.1 Evidence Strength Ladder (`verbatim/domain.py`, `verbatim/evidence/ladder.py`)

Every customer quote is graded on a 6-level Mom Test rubric. Both the model's original grade (`level`, `stance`, `hypothesis_id`) and any founder re-tag (`founder_level`, `founder_stance`, `founder_hypothesis_id`) are stored on `EvidenceCard` so the UI and Bias Mirror can compare them.

| Level | Exact Label | Weight (`Thresholds.level_weights`) | What Qualifies |
|---|---|---:|---|
| **L5** | `Commitment / money` | `5.0` | Money, time, or reputation spent or committed today (e.g., *"We pay 80 euros a month to a food-rescue courier"*). |
| **L4** | `Specific past behaviour` | `4.0` | A concrete past instance with when, what, or how much (e.g., *"Last Thursday we threw out 62 baguettes after a sudden thunderstorm"*). |
| **L3** | `Current workaround` | `3.0` | How they habitually handle the problem today (e.g., *"We usually just guess from last week's numbers in a spiral notebook"*). |
| **L2** | `Opinion` | `1.0` | General belief or complaint without a specific past instance. |
| **L1** | `Hypothetical` | `0.5` | Future-tense promise or conditional (*"I would probably try it out for a month"*, *"thirty euros sounds reasonable in theory"*). |
| **L0** | `Compliment` | `0.0` | Praise or encouragement with zero evidentiary weight (*"I love the idea, it sounds brilliant"*). |

### 4.2 Deterministic Verdict Rules (`verbatim/judgment/verdict.py`)

For a hypothesis with strong-interviewee threshold $k$ (default `3`):
- **Counted cards:** Non-rejected cards assigned to the hypothesis with stance `supports` or `contradicts`.
- **Support & Contradiction weights:**
  $$S = \sum_{c \in \text{supports}} \text{weight}(c.\text{level}), \qquad C = \sum_{c \in \text{contradicts}} \text{weight}(c.\text{level})$$
- **Distinct strong interviewees (`level >= 3`):** $n_{\text{pos}}$ (distinct interviewees with at least one supporting card at `L3..L5`) and $n_{\text{neg}}$ (distinct interviewees with at least one contradicting card at `L3..L5`). Multiple strong cards from the same interviewee count once toward $n_{\text{pos}}$ or $n_{\text{neg}}$.
- **Decision order (evaluated top-to-bottom):**
  1. **`Not enough evidence`** if $n_{\text{pos}} + n_{\text{neg}} < 3$ (`min_strong_interviewees`).
  2. **`Contradicted`** if $n_{\text{pos}} < k$ and ($C \ge S$ or $n_{\text{neg}} \ge n_{\text{pos}}$).
  3. **`Supported`** if $n_{\text{pos}} \ge k$ and $S \ge 2.0 \times C$ (`support_ratio`).
  4. **`Mixed`** otherwise.
- **Attached warnings (never silently folded into the label):**
  - `friends_strong`: `friend_family` interviewees make up $> 50\%$ of strong supporters.
  - `segment_concentration`: one segment provides $> 70\%$ of counted cards.
  - `small_n`: the project has fewer than `5` counted interviews.

---

## 5. Human Checkpoints & The Bias Mirror

### 5.1 Ten Human-in-the-Loop Checkpoints
See [docs/HUMAN_JUDGMENT.md](docs/HUMAN_JUDGMENT.md) for the complete table covering:
1. **Hypothesis Pre-Registration & Locking** (max 7 hypotheses; auto-locks when the first interview finishes; later edits increment `version` and append to `history`).
2. **Speaker Check Interrupt** (first 10 turns + distinct speaker names when a transcript lacks clean 2-speaker labels).
3. **One-by-One Card Review** (`accept`, `reject` with mandatory reason, `retag` preserving both grades).
4. **Challenge a Card** (±5 turns of context; a `revised` grade is coerced back to `upheld` with *"Kept as is: the transcript does not support the change."* unless the model cites a verbatim interviewee quote that passes `ground_quote`).
5. **Blind Verdict Call** (`GET /api/rounds/{rid}` omits `agent`, `with_edits`, `narrative`, and `steelman` keys completely while `status == "awaiting_blind"`).
6. **Steelman the No** (`POST /api/rounds/{rid}/final` returns `422 "Answer the Steelman the No before marking this Supported"` if `verdict == "Supported"` and `steelman_response` is blank).
7. **Final Verdict & Frozen Snapshot** (freezes round state at the blind call).
8. **Decision & Structured Tripwires** (`persevere` | `pivot` | `test_more` | `kill`, mandatory rationale, up to 3 tripwires that reopen the decision when a new interview's card matches).
9. **Action Approval Queue** (`.eml` and `mailto:` exports return `409 "Approve this action first"` until approved).
10. **PII-Checked Report Share Gate** (`find_pii` scans rendered Markdown/HTML against Presidio and `PiiMap` originals before export).

### 5.2 The Bias Mirror (`verbatim/judgment/bias_mirror.py`)
Every observation is computed using exact rational arithmetic (`fractions.Fraction`) over the founder's own review actions and ends with `— worth a second look.`:

| Bias Signal `kind` | Trigger Condition | Example Output |
|---|---|---|
| `asymmetric_acceptance` | Acceptance rate on supporting cards minus contradicting cards $> 0.30$, with $\ge 5$ reviewed on each side | *"You kept 9 of 10 cards that support H1 and 2 of 6 that contradict it — worth a second look."* |
| `friends_supporters` | $> 50\%$ of distinct interviewees with any supporting card (`L0..L5`) on a hypothesis are `friend_family` | *"2 of the 3 people cheering for H2 are friends or family — worth a second look."* |
| `segment_concentration` | One customer segment accounts for $> 70\%$ of all non-rejected cards | *"72% of your evidence comes from one segment (bakeries) — worth a second look."* |
| `goalpost_moved` | A hypothesis was added or edited after `locked_at` | *"You changed H1 after it was locked (1 edit) — worth a second look."* |
| `belief_stickiness` | Founder's `final_confidence >= prior_confidence` while the agent verdict is `Contradicted` or `Not enough evidence` | *"Your confidence in H3 stayed at 70% or rose, though the evidence says Contradicted — worth a second look."* |
| `optimistic_overrides` | Across $\ge 2$ rounds where founder and agent disagree, hopeful overrides (`VERDICT_RANK`) outnumber cautious ones | *"In 3 of your 4 disagreements with the agent you chose the more hopeful verdict — worth a second look."* |
| `edits_moved_verdict` | The round's `with_edits` verdict differs from the model-only `agent` verdict | *"Your edits moved H3 from Contradicted to Mixed — worth a second look."* |

---

## 6. Privacy, Pseudonymization & Provider Routing

### 6.1 Local Pseudonymization (`verbatim/privacy/pseudonymize.py`)
1. **Known-term sweep:** Founder-provided `known_terms` (interviewee name, company, custom redaction terms) and non-generic speaker labels are replaced with `[NAME_n]`.
2. **Presidio + spaCy NER & Pattern Recognizers:** Detects `PERSON`, `EMAIL_ADDRESS`, `PHONE_NUMBER` (including French `06 12 34 56 78` and `+33` formats), `IBAN_CODE`, `CREDIT_CARD`, and English/French street addresses (`12 rue de la Paix`). Organization and product names (`Excel`, `Hiboutik`) are preserved unless listed in `known_terms`.
3. **Whole-transcript identity propagation:** Any detected `PERSON` and its capitalized name tokens (*"Dubois"* from *"Marie Dubois"*)—including names split across consecutive turn boundaries—are swept across all turns so a name missed by NER in a later turn is still redacted to the same `[PERSON_1]` placeholder.
4. **Local-only re-identification:** `reidentify(text, mapping)` restores real names only for local UI display and approved local `.eml`/`mailto:` exports, never for LLM prompts or shared reports.

### 6.2 Provider Registry & Privacy Routing (`verbatim/llm/providers.py`)

| Provider | `trains_on_inputs` | `zero_retention` | `strong` Model | `second` Model (Cross-Family) | `fast` Model | Allowed for Interview Content? |
|---|---|---|---|---|---|---|
| **Groq** | `False` | `False` (unless ZDR) | `openai/gpt-oss-120b` | `qwen/qwen3-32b` | `llama-3.1-8b-instant` | **Yes** in `standard`; in `sensitive` only if `groq_zdr_confirmed=True` |
| **Ollama** | `False` | `True` (local) | `qwen3:8b` | `gemma3:4b` | `llama3.2:3b` | **Yes** (always allowed: `standard`, `sensitive`, and `VERBATIM_OFFLINE=1`) |
| **Gemini** | `True` | `False` | `gemini-2.5-flash` | `gemma-3-27b-it` | `gemini-2.5-flash-lite` | **Never** (blocked in code) |
| **Mistral** | `True` | `False` | `mistral-small-latest` | `open-mistral-nemo` | `ministral-8b-latest` | **Never** (blocked in code) |
| **OpenRouter** | `True` | `False` | `llama-3.3-70b-instruct:free` | `gemma-3-27b-it:free` | `llama-3.2-3b-instruct:free` | **Never** (blocked in code) |

---

## 7. Quickstart (Docker, Local Python/Node, Hosted Sandbox, Airplane Mode)

### 7.1 Docker Compose (Recommended Full Local Stack)

Starts `backend` (`:8000`), `frontend` (`:3000`), and `ollama` (`:11434`) with an automatic model-pull init container (`qwen3:8b`, `llama3.2:3b`, `gemma3:4b`):

```bash
cp .env.example .env   # optional: set VERBATIM_GROQ_API_KEY=gsk_...
docker compose up --build
```

- **Web App:** `http://localhost:3000`
- **FastAPI & Interactive OpenAPI Docs:** `http://localhost:8000/docs`
- **Local Ollama Endpoint:** `http://localhost:11434`

### 7.2 Local Development (No Docker)

**Prerequisites:** Python 3.12+, Node.js 20+, `ffmpeg` on `PATH` (for audio re-encoding).

```bash
# 1. Backend setup
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows PowerShell/CMD (or: source .venv/bin/activate on Linux/macOS)
pip install -e ".[dev]"
python -m spacy download en_core_web_md
python -m spacy download fr_core_news_md

# Optional: build data/demo_seed.db by running the pipeline on the Fournil dataset
# python ../scripts/build_demo_seed.py ../data/demo_seed.db

uvicorn verbatim.api.main:app --reload --port 8000
```

```bash
# 2. Frontend setup (in a second terminal)
cd frontend
npm install
npm run dev
```

### 7.3 Hosted Sandbox Mode (`VERBATIM_MODE=hosted`)

Used for the public demo deployment (Docker backend on Render's free tier at https://verbatim-c0ru.onrender.com, built from the root `Dockerfile` / `render.yaml`, plus the Vercel frontend; the same image also runs as a Hugging Face Docker Space via `scripts/deploy_space.py`):
- Requires an `X-Verbatim-Session` (UUIDv4) header on every API call (automatically generated and persisted in `localStorage` by `frontend/src/lib/session.ts`).
- On first request for a session, `data/demo_seed.db` is copied to `data/sandboxes/{session_id}.db`. Expired sandboxes (`> 24h`) are cleaned up automatically by `cleanup_sandboxes`.
- File uploads and pasted transcripts return `403 "Uploads are available in the local install — see README"`.
- Visitors can trigger `POST /api/demo/live-run` (`extra_id: 1 | 2 | 3`) to process an uncached Fournil transcript (`data/fournil/extra/extra_1..3.vtt`): 1 free run per session on the shared key, or unlimited runs by supplying a personal free Groq key in `X-Groq-Key` (redacted from all logs by `GroqKeyRedactor` and never written to disk).

```bash
make e2e-backend
```

### 7.4 Offline / Airplane Mode Verification

`scripts/airplane_check.py` sets `VERBATIM_OFFLINE=1`, monkeypatches `socket.socket.connect` to refuse any non-loopback address (`127.0.0.1` / `::1` only), and runs the real pipeline on `data/fournil/transcripts/interview_01.vtt` and `data/fournil/audio/interview_03.mp3` using local `faster-whisper` and local `ollama`:

```bash
python scripts/airplane_check.py
# Expected when local Ollama has the models pulled:
# OK: N calls, all ollama, 0 network
```

---

## 8. Configuration & Thresholds Reference

All environment variables use the `VERBATIM_` prefix (`backend/verbatim/config.py`):

| Environment Variable | Default | Description |
|---|---|---|
| `VERBATIM_MODE` | `"local"` | `"local"` (single DB, uploads enabled) or `"hosted"` (per-session sandbox DB, uploads disabled, live-run cap active). |
| `VERBATIM_DB_PATH` | `data/verbatim.db` | SQLite database path in `local` mode. |
| `VERBATIM_DEMO_SEED_PATH` | `data/demo_seed.db` | Seed database copied for each new visitor session in `hosted` mode. |
| `VERBATIM_SANDBOXES_DIR` | `data/sandboxes` | Directory holding per-session `{uuid}.db` files in `hosted` mode. |
| `VERBATIM_CHECKPOINT_DB_PATH` | `data/checkpoints.db` | LangGraph `SqliteSaver` checkpoint database. |
| `VERBATIM_GROQ_API_KEY` | `None` | Optional free-tier Groq API key (`gsk_...`). |
| `VERBATIM_OLLAMA_BASE_URL` | `http://localhost:11434/v1` | OpenAI-compatible base URL for local Ollama. |
| `VERBATIM_PRIVACY_MODE` | `"standard"` | `"standard"` (Groq → Ollama) or `"sensitive"` (Ollama only, unless `VERBATIM_GROQ_ZDR_CONFIRMED=true`). |
| `VERBATIM_GROQ_ZDR_CONFIRMED` | `False` | Set `true` only if your Groq account has Zero Data Retention confirmed. Never inherited by visitor `X-Groq-Key` headers. |
| `VERBATIM_OFFLINE` | unset | Set to `1` to force `allowed_chain` to return `ollama` models only. |
| `VERBATIM_INTERVIEWER_NAME` | `None` | Default interviewer name for automatic 2-speaker role mapping. |
| `VERBATIM_KEEP_AUDIO` | `False` | When `false`, uploaded audio files are deleted right after transcription (`Interview.audio_deleted_at`). |
| `VERBATIM_WHISPER_LOCAL_MODEL` | `"small"` | `faster-whisper` model size (`"small"` int8 on CPU, or `"large-v3-turbo"`). |

Nested threshold overrides use `VERBATIM_T__<FIELD>` (e.g. `VERBATIM_T__MIN_STRONG_INTERVIEWEES=3`, `VERBATIM_T__SUPPORT_RATIO=2.0`, `VERBATIM_T__FUZZY_MIN=90`, `VERBATIM_T__WINDOW_TOKENS=2500`).

---

## 9. REST & SSE API Reference

| Area | Method & Path | Description |
|---|---|---|
| **Health & Sandbox** | `GET /api/health` | Returns `{"status": "ok", "mode": "local" \| "hosted"}`. |
| | `POST /api/demo/live-run` | Hosted mode: runs `extra_1..3.vtt` into the visitor's sandbox (`202`, or `429` after 1 run without `X-Groq-Key`). |
| **Projects & Hypotheses** | `POST /api/projects` · `GET /api/projects` | Create or list projects (`name`, `idea`, `segments`, `interviewer_name`, `privacy_mode`). |
| | `POST /api/projects/{pid}/hypotheses` | Pre-register a hypothesis (`H1..H7`; an 8th returns `422 "At most 7 hypotheses"`). |
| | `PATCH /api/hypotheses/{hid}` | Update a hypothesis; if `locked_at` is set, increments `version` and appends to `history`. |
| | `POST /api/hypotheses/{hid}/lint` | Advisory Mom Test lint (`not_falsifiable`, `two_claims`, `vague_segment`, `solution_in_problem`). |
| **Interviews & SSE** | `POST /api/projects/{pid}/interviews` | Multipart upload (`.vtt`, `.srt`, `.txt`, `.mp3`, `.wav`, `.m4a`, `.ogg`, `.webm`). Requires `consent=true` (`422`), non-empty file (`422`), and unique SHA-256 content hash (`409 {"existing_id": n}`). |
| | `POST /api/projects/{pid}/interviews/paste` | JSON paste upload with the same consent and duplicate checks. |
| | `GET /api/interviews/{iid}` | Returns interview metadata, status, and locally re-identified turns. |
| | `GET / POST /api/interviews/{iid}/speaker-check` | Inspect first 10 turns / raw speaker names and resume the `speaker_check` interrupt. |
| | `POST /api/interviews/{iid}/retry` | Resume a failed interview from its last LangGraph checkpoint. |
| | `GET /api/projects/{pid}/events` | Server-Sent Events (`progress` stream) emitting `{interview_id, step, status, detail}`. |
| **Coaching** | `POST /api/projects/{pid}/lint-script` | Lint a draft interview script for `leading`, `hypothetical`, or `pitch` questions with suggested rewrites. |
| | `GET /api/interviews/{iid}/coaching` | List post-interview coaching notes (`talk_ratio`, `leading`, `hypothetical`, `pitch`, `missed_followup`). |
| **Evidence Board & Cards** | `GET /api/projects/{pid}/board` | Returns cards ordered "deciding first" (`needs_eye`, then cards in `cited_card_ids`), filterable by `hypothesis`, `stance`, `level_min`, `interview`. |
| | `POST /api/cards/{cid}/review` | Single-card `accept`, `reject` (requires `reason`), or `retag` (writes `founder_*` fields, sets `edited`). |
| | `POST /api/cards/{cid}/challenge` | Dispute a card's grade; revises only if a verbatim interviewee quote grounds the change. |
| | `POST /api/cards/{cid}/translate` | Machine-translates a card's quote to English with label `"Machine translation (not evidence)"`. |
| **Blind Verdict Rounds** | `POST /api/hypotheses/{hid}/rounds` | Start (or reuse open) round (`status="awaiting_blind"`), clearing `Hypothesis.new_evidence`. |
| | `POST /api/rounds/{rid}/blind` | Submit blind `{verdict, confidence}`; triggers `snapshot` and `narrate`, advancing to `"revealed"`. |
| | `GET /api/rounds/{rid}` | Returns round state; agent fields are absent until `"revealed"`. |
| | `POST /api/rounds/{rid}/final` | Submit final `{verdict, confidence, steelman_response?}`; enforces the Steelman gate on `"Supported"`. |
| | `GET /api/rounds/{rid}/since` | Lists card review edits made after the round's `snapshot_at` timestamp. |
| **Decisions & Actions** | `POST /api/projects/{pid}/decisions` · `GET .../decision` | Save a decision (`persevere` \| `pivot` \| `test_more` \| `kill`, required `rationale`, up to 3 `tripwires`). |
| | `POST /api/projects/{pid}/next-steps` | Requires a decision (`409 "Make a decision first"`); computes gaps, lints script, drafts follow-up emails. |
| | `GET /api/projects/{pid}/actions` | List queued actions (`email_draft`, `share_report`). |
| | `POST /api/actions/{aid}/approve` · `.../reject` | Approve or reject an action in the queue. |
| | `GET /api/actions/{aid}/export?format=eml\|mailto\|md\|html` | Export an approved action (`409` if unapproved, or `409` if `find_pii` detects personal data in a report). |
| **Report, Cost & Telemetry** | `GET /api/projects/{pid}/report` · `POST .../share` | Preview the pseudonymized Evidence Report + Customer Language Bank, or queue a share action. |
| | `GET /api/projects/{pid}/cost` | Token totals, call counts, cache hits, fallbacks, breakdown by step/model, and `euros: "€0.00"`. |
| | `GET /api/cards/{cid}/trace` | RunLog provenance (`extract`, `second_opinion`, `challenge`) for a specific card. |
| | `POST /api/telemetry` · `GET /api/projects/{pid}/thinking-time` | Log screen `enter`/`leave` events and compute `judgment_s`, `grunt_s`, and thinking-time `share`. |

---

## 10. The Fournil Benchmark Dataset & Evaluation Harness

### 10.1 The Fournil Dataset (`data/fournil/`)
**Fournil** is a synthetic discovery project testing *"Daily bread-demand forecasting for independent French bakeries"* across 3 segments (`independent`, `franchise`, `village`) and 3 pre-registered hypotheses:
- **H1 (`problem`, $k=3$):** *"Unsold bread is a costly daily pain for independent bakeries"* → **Ground-truth verdict: `Supported`** (6 interviewees describe concrete `L4/L5` daily waste costs).
- **H2 (`wtp`, $k=3$):** *"Bakery owners would pay €30/month for demand forecasting"* → **Ground-truth verdict: `Not enough evidence` (The Compliment Trap)** (6 supporting cards across 3 interviewees, all at `L0` Compliment or `L1` Hypothetical, with 2 of the 3 cheerleaders being `friend_family` so `friends_supporters` fires in the Bias Mirror, plus 1 `L4` contradicting card from an owner who cancelled a €25/month plugin).
- **H3 (`customer`, $k=3$):** *"The owner personally decides daily production quantities"* → **Ground-truth verdict: `Contradicted`** (6 interviewees explain at `L4` that the head baker, night tourier, or franchise POS sets the daily bake sheet, not the owner).

The dataset includes:
- `data/fournil/scripts/interview_01..08.md`: 8 full-length scripts (1,500–2,250 words each; `01..07` in English, `08` in French).
- `data/fournil/transcripts/interview_01..08.vtt` & `extra/extra_1..3.vtt`: WebVTT transcripts with `<v Speaker>` tags and 150 wpm timestamps (`scripts/scripts_to_vtt.py`).
- `data/fournil/audio/interview_01..07.mp3`: Spoken MP3 audio rendered via `scripts/tts_render.py`.
- `data/fournil/ground_truth.yaml`: Planted verbatim quotes, grades, coaching flags, verdicts, and bias notes, verified by `backend/tests/data/test_fournil_dataset.py`.

### 10.2 Running the Evaluation Harness (`evals/`)

`evals/run_eval.py` runs the real pipeline on the 8 Fournil transcripts and scores the extracted cards, levels, stances, coaching notes, and verdicts against `data/fournil/ground_truth.yaml` using `evals/metrics.py`:

```bash
make eval PROFILE=groq      # Runs against Groq free tier (requires VERBATIM_GROQ_API_KEY)
make eval PROFILE=local     # Runs against local Ollama
make frugality-table        # Renders evals/results/FRUGALITY.md from recorded runs
```

- **Targets:** Extraction recall `≥ 0.80`, Level within-one accuracy `≥ 0.85`, Tokens per interview `≤ 15,000`.
- **Current status:** See [`evals/results/FRUGALITY.md`](evals/results/FRUGALITY.md). No fabricated numbers are committed; run `make eval` with a live model to populate `evals/results/`.

### 10.3 Estimates (Not Yet Measured)

Both figures below are estimates built from counted inputs and stated assumptions, with the arithmetic shown in the linked files. Measured numbers will replace them.

- **Calls and tokens per run** ([`docs/AI_DISCLOSURE.md`](docs/AI_DISCLOSURE.md) §2): one interview takes about **4–5 model calls and roughly 10,000 tokens** (range 6,000–15,000). The full Fournil workflow (8 interviews, 3 verdict rounds, next-steps planning) takes about **55 calls and roughly 100,000 tokens** (range 70,000–150,000), at €0.00 on Groq's free tier or local Ollama. Prompt sizes and call counts come from the code; answer lengths are assumed, and hidden reasoning tokens are not included. `python scripts/disclosure_stats.py data/demo_seed.db` prints the measured figures once the demo data is built with a real model.
- **Time saved** ([`docs/TIME_SAVED.md`](docs/TIME_SAVED.md)): for 6 interviews checked against 3 hypotheses, manual reading, copying and counting drops from about **2 hours to about 20 minutes**. After the ~8 minutes of deliberate thinking Verbatim adds (blind call, steelman), the net saving is about **1.5 hours, or roughly 15 minutes per interview** (range 1 h 10 min to 2 h 10 min). A timed study ([`docs/study/PROTOCOL.md`](docs/study/PROTOCOL.md)) will replace this estimate.

---

## 11. Repository Structure

```text
.
├── backend/
│   ├── Dockerfile                     # Python 3.12 + ffmpeg + spaCy models (port 7860)
│   ├── pyproject.toml                 # Backend dependencies, pytest & ruff config
│   ├── verbatim/
│   │   ├── config.py                  # Settings & Thresholds (VERBATIM_ env prefix)
│   │   ├── db.py                      # SQLite engine helpers & engine_for_request seam
│   │   ├── domain.py                  # Enums (Level, Stance, Verdict, ...) & views
│   │   ├── models.py                  # SQLModel tables (Project, Hypothesis, EvidenceCard, ...)
│   │   ├── api/                       # FastAPI routers (projects, interviews, cards, rounds, ...)
│   │   ├── coaching/                  # Talk ratio, question linter, missed follow-up detector
│   │   ├── evidence/                  # Ladder weights, verbatim ground_quote, extraction, 2nd opinion
│   │   ├── hypotheses/                # Pre-registration, locking, goalpost_moves, hypothesis lint
│   │   ├── ingest/                    # VTT/SRT/TXT parsers, ffmpeg re-encode, Whisper, speaker label
│   │   ├── judgment/                  # compute_verdict, bias_mirror, challenge, narrative/steelman, tripwires
│   │   ├── llm/                       # Versioned prompts/*.md, provider registry, client, scheduler, cache
│   │   ├── pipeline/                  # LangGraph graphs (interview_graph, round_graph, next_steps_graph)
│   │   ├── planning/                  # Evidence gaps, next_interview_plan, draft_followups
│   │   ├── privacy/                   # Presidio + spaCy pseudonymize, reidentify, find_pii
│   │   └── report/                    # Evidence report builder, language_bank, Jinja2 HTML template
│   └── tests/                         # 974 backend unit, integration & dataset tests
├── frontend/
│   ├── Dockerfile                     # Next.js 15 production container (port 3000)
│   ├── playwright.config.ts           # E2E & axe-core accessibility test config
│   ├── e2e/                           # compliment-trap.spec.ts & a11y.spec.ts
│   └── src/
│       ├── app/                       # App Router pages (/p/[pid]/hypotheses, board, verdict/[hid], ...)
│       ├── components/                # AppShell, CostMeter, EvidenceCard, BlindCall, Reveal, Steelman, ...
│       └── lib/                       # Typed API client (api.ts), session/BYO key, screen telemetry
├── data/fournil/                      # Fournil project.yaml, scripts/, transcripts/, extra/, audio/, ground_truth.yaml
├── evals/                             # metrics.py, run_eval.py, results/FRUGALITY.md
├── scripts/                           # scripts_to_vtt.py, tts_render.py, build_demo_seed.py, airplane_check.py, disclosure_stats.py, deploy_space.py, render_architecture.py
├── space/README.md                    # Hugging Face Space Docker configuration card
├── docs/                              # Architecture, AI_DISCLOSURE, HUMAN_JUDGMENT, RESPONSIBLE_AI, TIME_SAVED, study/
├── docker-compose.yml                 # Full local stack: ollama + ollama-pull + backend + frontend
└── Makefile                           # Shortcuts for eval, frugality-table, demo-seed, local, airplane-check
```

---

## 12. Testing & Verification

```bash
# 1. Backend linter & full test suite (974 tests, runs offline with zero API keys)
cd backend
.venv\Scripts\python -m ruff check verbatim tests
.venv\Scripts\python -m pytest -q

# 2. Frontend component unit tests (Vitest + Testing Library)
cd ../frontend
npx vitest run

# 3. End-to-end Compliment Trap & WCAG 2.2 AA accessibility tests (Playwright + axe-core)
npx playwright test e2e/compliment-trap.spec.ts
npx playwright test e2e/a11y.spec.ts
```

---

## 13. Submission & Governance Documents

- **[docs/AI_DISCLOSURE.md](docs/AI_DISCLOSURE.md):** Runtime models, provider roles, free-tier/open-weight plans, `trains_on_inputs` policies, `scripts/disclosure_stats.py` integration, an estimate of calls and tokens per run, and build-time AI disclosure.
- **[docs/HUMAN_JUDGMENT.md](docs/HUMAN_JUDGMENT.md):** All 10 human checkpoints mapped by *Agent Does / Human Decides / Why It Stays Human*.
- **[docs/RESPONSIBLE_AI.md](docs/RESPONSIBLE_AI.md):** Synthetic data & consent gate, Presidio + spaCy PII handling, privacy modes, audio deletion, cultural/linguistic biases, and failure analysis.
- **[docs/TIME_SAVED.md](docs/TIME_SAVED.md) & [docs/study/PROTOCOL.md](docs/study/PROTOCOL.md):** Time-saved estimate with the arithmetic shown, before/after workflow comparison, between-subjects study protocol, `manual_template.csv`, and live `/thinking-time` telemetry definitions.
- **[docs/REUSE.md](docs/REUSE.md):** Declaration of reused patterns and pre-kickoff design specs.
- **[docs/VIDEO_SCRIPT.md](docs/VIDEO_SCRIPT.md) & [docs/DEVPOST.md](docs/DEVPOST.md):** 3-minute demonstration script and Devpost submission text.

---

## 14. Résumé en français

**Verbatim** est un agent open-weight et gratuit (`0,00 €` de coût d'exécution) conçu pour transformer les entretiens de découverte client (*Customer Discovery* / *The Mom Test*) en preuves vérifiées mot à mot et graduées (`L0` Compliment à `L5` Engagement financier), tout en protégeant la vie privée des interviewés et le jugement stratégique du fondateur :

1. **Séparation stricte entre lecture IA, calcul déterministe et décision humaine :** Les modèles de langage (Groq en niveau gratuit ou Ollama en local) ne servent qu'à extraire des citations candidates et rédiger du texte. Tout score, poids (`S`, `C`), pourcentage, verdict (`Supported`, `Contradicted`, `Mixed`, `Not enough evidence`) et signal de biais cognitif est calculé de manière déterministe en Python.
2. **Confidentialité locale dès l'ingestion (`Presidio` + `spaCy` FR/EN) :** Avant tout appel à un modèle, les noms de personnes, numéros de téléphone français (`06...`, `+33`), adresses postales, e-mails, IBAN et termes connus (`known_terms`) sont remplacés localement par des balises stables (`[PERSON_1]`, `[PHONE_1]`). La table de correspondance (`PiiMap`) ne quitte jamais SQLite, et les fournisseurs qui entraînent leurs modèles sur les entrées (`trains_on_inputs=True`) sont bloqués par le code.
3. **Zéro citation inventée et respect de la langue d'origine :** Chaque citation extraite est vérifiée caractère par caractère dans les tours de parole de l'interviewé (`ground_quote`) ; les paroles de l'intervieweur ne peuvent jamais devenir des preuves. Les citations en français (`interview_08`) restent en français comme preuve primaire, et toute traduction anglaise est affichée sous l'étiquette explicite `Machine translation (not evidence)`.
4. **Garde-fous contre le biais de confirmation (*The Compliment Trap*) :** Pré-enregistrement et verrouillage automatique des hypothèses dès le premier entretien, appel à l'aveugle (*Blind Verdict*) avant que le serveur ne révèle le verdict de l'agent, obligation de répondre par écrit au contre-argumentaire (*Steelman the No*) avant de pouvoir valider une hypothèse comme `Supported`, miroir de biais (*Bias Mirror*), décisions assorties de déclencheurs (*Tripwires*), et file d'approbation sans aucun code d'envoi d'e-mail automatique.
