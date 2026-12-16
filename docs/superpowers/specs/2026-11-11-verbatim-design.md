# Verbatim: design document

*Customer-interview evidence agent for early-stage founders.*
Working name **Verbatim**. Tagline: *"Hear what customers said, not what you hoped."*
Written 2026-11-11 for the HETIC "AI Agents for Founders Challenge 2026".
This document is ideation, done before the 2026-11-16 kickoff (the organizers encourage this). It contains no project code. All project code is written from 2026-11-16 on.

---

## 1. Intent and the why

### The task
Early-stage founders run customer-discovery interviews to find out whether a problem is real, who has it, and whether anyone will pay. After a batch of 5–10 interviews comes **synthesis**: re-listening, pulling quotes, tagging, comparing against what they believed, and deciding what to do next.

Synthesis is slow. Our estimate, to be measured, is about 9 hours for six 40-minute interviews. It also goes wrong in a predictable way. Founders hear what they hoped to hear. Compliments ("great idea!") and hypotheticals ("I'd definitely pay for that") feel like validation but are the weakest evidence there is. Interviews with friends skew positive. Leading questions plant the answer. The founder then concludes the idea is validated and builds the wrong thing.

### The agent
Verbatim takes over the slow part of synthesis: transcription, quote extraction, tagging, counting and cross-referencing. It then structures the moment of judgment so the founder can't easily fool themselves. It never decides whether the idea is good. It shows the evidence, grades how strong it is, and makes the founder confront the strongest counter-evidence before committing to a verdict.

### Why this fits the hackathon
- **Theme.** "AI should not think for founders. It should free them to think better." Verbatim is built around that sentence. It moves the founder's time from grunt work to judgment, and its checkpoints are made to provoke thought, not to click through.
- **Judging weights** (from the rules page):

| Criterion | Weight | How Verbatim scores |
|---|---|---|
| Business value & time saved | 25% | A universal, recurring founder task. Time saved is *measured* in a small study, and so is "thinking time". |
| Human judgment by design | 20% | Pre-registered hypotheses, blind verdict, Steelman the No, bias mirror, decision tripwires. Judgment is the product. |
| Agent design & reliability | 20% | Every quote is checked by code, every number is computed by code, there is a public eval scorecard on planted-truth data, and a second model is used only when the first is unsure. |
| Frugality & accessibility | 15% | Groq free tier or fully local open-weight models (works with Wi-Fi off), each interview is processed once and cached, there is a cost meter, and it runs on an 8 GB laptop, in English and French. |
| UX | 10% | One calm flow: hypotheses, interviews, evidence board, verdict, decision. |
| Docs & responsible AI | 10% | PII is removed before any model call, there is a consent gate, providers are routed by their data policy, and failure cases are documented from the evals. |

There is also a separate EUR 150 **Critical Thinking by Design Award**. Verbatim's checkpoint design targets it directly.

- **Jury.** HETIC's Master's program trains future CMOs. Voice-of-customer and customer language are marketing's raw material, so the "customer language bank" is a deliberate nod to that audience.

### Prior art
Commercial research repositories with AI synthesis exist: Dovetail, Nugget AI, Intervool, and similar. They are mostly paid and aimed at research teams. We found no open-source tool that is focused on founders, tests hypotheses, and is designed against self-deception. That is the gap.

---

## 2. Goals, non-goals, anti-goals

### Goals
1. Cut the time from "I finished my interviews" to "I made an evidence-based decision" by a measured large margin (target ≥ 70%), without lowering decision quality.
2. Make the founder's decision **better** than without the tool, measured by catching planted traps: compliments, friend bias, hypotheticals.
3. Run entirely on free tiers or open-weight models, with a token cost per run that is measured and published.
4. Be demoable end to end in 3 minutes, including the human checkpoints.
5. Be genuinely usable after the hackathon by real founders, locally and privately.

### Non-goals
- Recruiting interviewees or building lead lists.
- Conducting the interview live (no in-call nudges).
- Being a general meeting summarizer, CRM or research repository.
- Accounts, teams, permissions or billing. The product is single-user and local-first. The hosted demo is a per-browser sandbox.
- Market sizing or web research. There is one optional, clearly separated stretch item; see §6.

### Anti-goals (failure even if it technically works)
- An agent that tells the founder whether their idea is good.
- A summary that smooths over disagreement or turns "mixed" into "positive".
- Any number (count, percentage, score) produced by the LLM rather than computed by code.
- Any quote shown to the founder that does not exist verbatim in the transcript.
- Any external action (email, sharing) without explicit founder approval. The app itself never sends anything.
- Checkpoints that become click-through: an "accept all" button, or walls of cards nobody reads.
- Generating fake "customer personas" or simulated interviewees for analysis. Synthetic interviews exist only as labelled test and demo data.
- Using real third parties' personal data in the public demo.
- Anything that needs a paid plan, credits or a card at runtime.

---

## 3. Constraints

- **Rules.** Project code must be created between 2026-11-16 09:00 and 2026-12-18 17:00, Paris time (17:00 Paris is 21:30 IST; aim to submit on 2026-12-17). Pre-existing open-source components are allowed if declared; keep `docs/REUSE.md` as a running list. AI-assisted building (Claude Code, plus any LLM used to draft synthetic data) must be declared.
- **Team.** The rules require 2–4 enrolled students. **Rohan is currently solo and does not speak French.** At least one teammate must be recruited before submission (Devpost "Find teammates"); a solo entry is ineligible.
  The plan assumes a solo build with Claude Code. If a teammate joins, they own the time-saved study (§8.3), the video (§9) and an independent QA pass. The team must be eligible and listed on Devpost by the deadline.
- **Equal Access AI Policy.** Runtime models must be free to access, either open-weight or a free tier. The free-tier facts below are as published in November 2026 and must be re-verified at build time.
  - **Groq free tier.** No card needed. Limits are per organization and per model; the published sample for large models is roughly 30 requests/min, about 1K requests/day, about 8K tokens/min and about 200K tokens/day. `whisper-large-v3-turbo` is included at roughly 7,200 audio-seconds/hour and 28,800/day, with an upload cap that may be 25 MB on the free tier. Groq says it does not retain inference data by default and offers a zero-data-retention toggle. **This is the primary hosted provider.**
  - **Ollama (local).** Open-weight models, no limits, private. **This is the fallback and the "sensitive"/offline mode.**
  - **Gemini free tier and Mistral Experiment.** Free-tier inputs may be used to improve or train their models. They are never used for interview content, and are disabled by default.
  - **OpenRouter `:free`.** About 50 requests/day without purchased credits. Backup only for non-sensitive calls; disabled by default.
  - **Cerebras.** No longer a standing free tier (it needs a card and trial credits). Not used.
- **Judges test for free.** A hosted demo with no signup, a pre-computed demo project (zero tokens to explore), a capped live run, and an optional BYO free Groq key. Plus a one-command local install.
- **Data.** Rules strongly recommend synthetic or public data. The public demo uses only synthetic interviews, voiced by teammates who consent.
- **Language.** The Devpost page is in English. Docs are in English with a short French summary. The UI and interviews support English and French.

---

## 4. Who uses it, and the flow

**User:** a pre-seed or pre-product-market-fit founder, often a student founder or incubator team, running 5–15 interviews per batch.

A **project** is one discovery effort. A founder works through it in this order; checkpoints are marked **[CP]**:

1. **Set up.** A one-line idea and the target segment(s).
2. **Pre-register hypotheses [CP].** 3–7 hypotheses. Each has: a statement; a type (problem / customer / solution / willingness-to-pay); a **falsification threshold** ("I'm wrong if fewer than *k* interviewees show strong supporting evidence"), stored as a number *k* plus free text; and the founder's prior confidence (%). The agent may *suggest* edits, for example "this isn't falsifiable" or "two claims in one". The founder writes and owns them.
   Hypotheses **lock** when the first interview is analysed. Edits after that are allowed but versioned and shown as "goalpost moved" in the bias mirror.
3. **Prepare the interview (question linter).** The founder pastes their script. The agent flags leading, hypothetical ("Would you…?") and pitching questions and suggests rewrites about past behaviour. These are suggestions only.
4. **Add interviews.** Upload audio or a transcript, or paste text. Metadata: pseudonym, segment, relationship (stranger / warm intro / friend-family), date, language. **Consent gate:** a required tick box ("this person agreed to be recorded and analysed"). The app also offers a consent line for the founder to read at the start of a call.
5. **Speaker check [CP].** For audio or unlabelled transcripts, the agent guesses who is the interviewer and who is the interviewee. The founder confirms or fixes the first ~10 turns in one quick screen. Labelled Zoom, Meet or Teams transcripts skip this step.
6. **Processing (background).** Each interview runs through the pipeline in §7.1 once and is cached. A progress bar and the cost meter update live.
7. **Evidence board [CP].** Cards are grouped by hypothesis. Each card shows the quote, the interviewee pseudonym, the strength level, the stance (supports / contradicts) and a one-line rationale. Clicking a card opens the transcript at that turn.
   The founder can **accept**, **reject** (a reason is required), **re-tag** (hypothesis, stance or level), or **challenge** a card (§5.5).
   The board leads with **deciding cards**: those that most affect a verdict, plus any flagged "needs your eye". The founder reviews what matters, not everything. There is no "accept all".
8. **Coaching.** Per interview: interviewer talk ratio, leading, hypothetical and pitching questions, and **missed follow-ups** ("She said she throws away €40 of bread a day — you changed topic").
9. **Verdict, per hypothesis [CP]: the core moment.**
   1. **Blind call.** The founder picks Supported, Contradicted, Mixed or Not enough evidence, plus a confidence. The agent's view is hidden. This is enforced by the server (§5.1).
   2. **Reveal.** The agent's verdict appears with counts computed by code, its reasoning, and the cited cards. Disagreements between the two are highlighted, with the strongest disconfirming evidence shown first.
   3. **Steelman the No.** Required whenever the founder's final verdict is Supported. The agent writes the strongest case against the hypothesis using only cited cards, and the founder must answer it in writing.
   4. **Final verdict.** The founder can keep or change their call. Both calls are stored.
10. **Decision [CP].** For the whole project: Persevere / Pivot / Test more / Kill, plus a written rationale and up to 3 **tripwires**, structured as "evidence of strength ≥ L*n* that contradicts H*x*". If a later interview meets a tripwire, the decision reopens automatically with a notice.
11. **Next steps.**
    - A **next-interview plan**: the thinnest hypotheses, missing segments, who to talk to next, and a tailored script.
    - **Follow-up email drafts** (thank-you, ask for a referral). These go to an **approval queue [CP]**. Approved drafts are exported (copy, `mailto:` or `.eml`). The app never sends them.
12. **Report.** A shareable read-only evidence report (hypotheses, evidence, verdicts, decisions and reasons) and the **customer language bank** (pains in customers' exact words, each linked to its quote). Sharing or publishing is an approval-gated action, and a PII check runs before export.

---

## 5. The judgment features: precise behaviour

### 5.1 Blind verdict is enforced in code
The API must not return the agent's verdict, reasoning or steelman for a hypothesis until the founder's blind verdict for that hypothesis is stored. The UI hiding it is not enough. The verdict-computing step must also never receive the founder's prior confidence, blind call or idea pitch, so it can't drift toward what the founder hopes. Only the hypotheses and the cards go in.

### 5.2 Evidence strength ladder
Every card gets exactly one level:

| Level | Name | Example | Weight |
|---|---|---|---|
| L5 | Commitment / money | "We pay €200 a month for a workaround", pre-order, signed letter of intent | 5 |
| L4 | Specific past behaviour | "Last Tuesday I spent 3 hours redoing the order sheet" | 4 |
| L3 | Current workaround, described generally | "We usually just guess from last week's numbers" | 3 |
| L2 | Opinion / general statement | "Waste is a big problem for us" | 1 |
| L1 | Hypothetical / future | "I'd definitely pay for that" | 0.5 |
| L0 | Compliment / politeness | "Great idea!" | 0 |

Weights live in config and are shown in the UI ("why compliments count zero").

### 5.3 Agent verdict is deterministic code, not the LLM
For each hypothesis, using **accepted or pending** cards (rejected cards are excluded):
- Compute the support weight S and contradict weight C (sums of level weights).
- Compute *n*_strong⁺ (distinct interviewees with ≥ L3 support) and *n*_strong⁻ (≥ L3 contradiction).
- Rules (defaults in config):
  - **Not enough evidence** if *n*_strong⁺ + *n*_strong⁻ < 3.
  - **Contradicted** if *n*_strong⁺ < the founder's *k*, **and** (C ≥ S or *n*_strong⁻ ≥ *n*_strong⁺).
  - **Supported** if *n*_strong⁺ ≥ *k* **and** S ≥ 2·C.
  - **Mixed** otherwise.
- **Warnings** are attached, not merged into the verdict: more than half the strong support comes from friends or family; more than 70% of the evidence comes from one segment; *n* < 5 interviewees in total.

The LLM only writes the **narrative** explaining the verdict. It is given the computed facts and the card IDs, and must cite them. Any number in the narrative is checked against the computed facts; if one doesn't match, the narrative is regenerated once and then falls back to a template.

**What the founder's edits can and cannot move** (my call, so card review can't be used to argue the agent into agreement):
- Every card keeps the **model's original grade** (level, stance, hypothesis) next to any founder edit. Neither overwrites the other.
- The **agent verdict** is always computed from the model's original grades, after removing cards the founder *rejected*. Re-tags do not change it.
- A second figure, **"with your edits"**, uses the founder's re-tags. If the two differ, both appear on the reveal screen, and the bias mirror adds a note: "your edits moved this from Contradicted to Mixed".
- **Rejections** move the agent verdict, so they need a reason. Their effect is visible: the reveal lists "excluded by you: 3 cards (2 contradicting)", and asymmetric rejection feeds the bias mirror (§5.4).
- **Snapshots.** The verdict is frozen as a snapshot when the founder submits the blind call. Edits made after the reveal never alter that snapshot. They show up as a "since your verdict" change log.
- **New interviews.** When a new interview finishes processing, it runs the tripwire check, and any hypothesis whose computed verdict would change gets a "new evidence" badge. The founder can start a **new blind round** for that hypothesis, which means a fresh blind call and then a fresh reveal. Old rounds stay in the history.

### 5.4 Bias mirror (computed from the founder's own actions)
These are shown as factual notes worded as "worth a second look", never as accusations:
- **Asymmetric acceptance.** The acceptance rate of supporting cards versus contradicting cards. Flagged if the gap is more than 30 points and each side has at least 5 cards.
- **Friends and family share among supporters.** Of the interviewees who gave *any* supporting card (any level), what share are friends or family. Flagged if over 50%.
  This is deliberately different from the §5.3 warning, which only counts strong support (L3 and above). The bias mirror is about *who is cheering*. The §5.3 warning is about *what the verdict rests on*. This difference is what lets the compliment trap in §8.1 trigger the bias note.
- **Segment concentration.** Flagged if one segment provides over 70% of the evidence.
- **Goalpost moves.** Hypotheses edited after they locked.
- **Belief stickiness.** The final confidence is unchanged or higher despite an agent verdict of Contradicted or Not enough evidence.
- **Optimistic overrides.** How often the founder's final verdict is more positive than the agent's, compared with how often it is more negative.

### 5.5 Challenge a card
The founder writes why a card is wrong. The agent re-reads ±5 turns of transcript around the card and must answer **upheld** (citing quotes) or **revised** (new level, stance or hypothesis, also citing quotes).
The prompt treats the founder's challenge as a claim to check against the transcript, not as an instruction. It must not revise without textual support. Every challenge and its outcome is logged and visible in the report.

### 5.6 Tripwires
These are structured (hypothesis, stance, minimum level) so they can be checked in code, with free text for display. They are checked whenever a new interview finishes processing.

### 5.7 Second opinion
A card gets regraded by a **different model family** when the first model's self-reported confidence is low, or when its level is on the L2/L3 border (the boundary that changes verdicts). This is capped at about 20% of cards per interview.
If the two models disagree, the card gets a "needs your eye" badge and goes to the top of the board. The two answers are never averaged.

### 5.8 Languages and translation
- Hypotheses and interviews can each be in English or French, and they can differ. Extraction and grading handle the cross-language case, and the evals measure it separately: English hypothesis against French transcript.
- The **original verbatim quote is always the evidence**. The UI can show a machine translation under it, labelled "Machine translation (not evidence)". Translations are never used for grounding, counting or the language bank.
- The customer language bank keeps phrases in their original language, with the same optional labelled translation.
- The English video and Devpost page show French quotes with the labelled translation underneath.

### 5.9 Socratic mode (could-have)
A toggle on the verdict screen. Instead of the narrative, the agent asks 3–5 questions generated from evidence gaps, such as "Which interviewee described paying for anything today?" Each answer is revealed by clicking through to the linked cards.

---

## 6. Feature priorities

**Must** (the demo and the judging depend on these):
- Projects
- Hypothesis pre-registration with locking and version history
- Transcript ingestion: VTT, SRT, TXT, MD and paste, with speaker labels where present
- Consent gate
- PII pseudonymization
- Card extraction with code-checked quotes
- The strength ladder
- The evidence board with jump-to-transcript
- Card review: accept, reject and re-tag
- Deterministic verdict
- Blind verdict, enforced by the server, then the reveal
- Steelman the No
- Bias mirror: at least asymmetric acceptance, friends-and-family share and goalpost moves
- The decision with rationale
- The approval queue with email-draft export
- The run log and cost meter
- The provider layer (Groq and Ollama)
- The pre-computed demo project
- The synthetic dataset and eval harness
- The hosted demo and the one-command local install
- All submission docs

**Should:**
- Audio transcription: Groq Whisper, and a local faster-whisper path
- Speaker check
- Question linter
- Missed follow-ups and talk ratio
- Money signals: current spend, workarounds and who holds the budget, extracted as card tags
- Next-interview plan
- Tripwires
- Challenge a card
- Second opinion
- The shareable report page and the customer language bank
- The airplane-mode demo (fully local, including transcription)

French *interviews* stay supported (§5.8). A French *UI* moves to Could, because Rohan can't review French copy.

**Could:**
- A French UI
- Socratic mode
- Co-founder blind vote: several named voters on one machine, with their disagreements surfaced before the agent's view
- Export to Notion or Google Sheets
- Optional Langfuse tracing
- "Outside signal": Hacker News Algolia search for the same pain. It stays clearly separate from interview evidence and never counts toward verdicts.

**Won't (this hackathon):**
- Live in-call nudges
- Automatic sending of anything
- Synthetic personas
- Authentication
- Multi-tenant hosting

---

## 7. How it works

### 7.1 Per-interview pipeline
This runs once per interview, and each step is cached by `sha256(step, prompt_version, model, input)`:

1. **Normalize input.** Parse VTT, SRT, TXT or paste into turns (speaker, start, end, text). For audio: re-encode to 16 kHz mono at low bitrate with ffmpeg, split into chunks if needed to stay under the free-tier upload cap, then transcribe with `whisper-large-v3-turbo` (Groq or local faster-whisper) using segment timestamps.
2. **Speaker attribution.** Keep labels where they exist. Otherwise an LLM labels turns as interviewer or interviewee, and the speaker-check checkpoint (§4.5) confirms.
3. **Pseudonymize.** Use Presidio with English and French recognizers. Replace PERSON, EMAIL, PHONE, IBAN, CREDIT_CARD and street addresses with stable placeholders such as `[PERSON_1]`. Also replace the interviewee's real name and company from the metadata, plus a founder-defined redaction list. **Keep product and tool names**, because they are evidence ("we use Excel").
   The mapping stays in the local database. Models only ever see pseudonymized text. The UI re-identifies the text for display.
4. **Extract cards.** Process **interviewee** turns in windows of about 2.5K tokens with a little overlap. The structured output gives, per card: the quote, turn IDs, hypothesis ID or "none", stance, level, kind tags (money / workaround / behaviour / emotion / opinion / hypothetical / compliment), a one-line rationale and the model's self-reported confidence. The output is validated against a schema with one repair retry.
5. **Ground quotes in code.** Normalize case, punctuation and whitespace. Accept an exact substring match within the cited turns. Otherwise accept a rapidfuzz partial match of at least 90 within those turns. Otherwise **reject** the card and log it as "fabricated / unmatched".
   Also reject any quote that falls inside an interviewer turn. Store character spans and timestamps.
6. **Second opinion** on the borderline subset (§5.7).
7. **Coaching.** Talk ratio comes from turn word counts (code). Interviewer questions are classified as leading, hypothetical or pitching (LLM, questions only).
   For missed follow-ups, a cheap keyword and number heuristic first picks candidate interviewee turns (money, time, workaround, emotion). The LLM then checks only those turns against the next interviewer turn, so token use stays low.
8. **Tripwire check** against existing decisions.

Then, per project: verdict computation (code), narrative and steelman (LLM, citations checked), and the next-interview plan (LLM, given only gaps and counts).

### 7.2 Orchestration and checkpoints
- **LangGraph** (it's on the hackathon's resource list) orchestrates the per-interview graph and the project graph. Human checkpoints are graph interrupts with a persistent checkpointer, so the agent visibly pauses and resumes at speaker check, verdict, decision and action approval. That makes the architecture diagram match the product's checkpoints one to one.
- The UI is still non-linear: the founder can review cards in any order. Checkpoint **rules** (§5.1, the approval queue) are enforced by the API, whatever path the UI takes.

### 7.3 Providers, budget and rate limits
- **One OpenAI-compatible client** covers Groq, Ollama and the optional providers. Structured output uses schema validation plus a retry (for example, the `instructor` library; the choice is the builder's).
- **Model roles,** chosen from Groq's current free-tier list at build time:
  - A strong model for extraction, verdict narrative and steelman.
  - A small, fast model for question classification and missed-follow-up checks.
  - A **different family** for the second opinion.
  - Local profiles: an "8 GB laptop" profile with a 3–4B model, and a "16 GB" profile with an 8B model.
- **Rate-limit-aware scheduler.** A token bucket per (provider, model) reads Groq's rate-limit headers and queues calls. Because limits are per model, steps are spread across models to multiply throughput.
  On a limit error it backs off. If retries run out, it falls back to the next provider in the chain allowed by the current privacy mode. Fallbacks are logged and shown.
- **Budget targets** (to be checked by evals):
  - ≤ 15K tokens per 40-minute interview.
  - ≤ 100K tokens per 6-interview project, including verdicts.
  - Synthesis works from cards, never from full transcripts.
- **Privacy modes:**
  - *Standard:* Groq, then Ollama.
  - *Sensitive:* Ollama only (or Groq with zero data retention turned on, if the founder confirms they've enabled it).
  - Providers that may train on inputs are never used for interview content in any mode.
- **Cost meter:** tokens, calls, cache hits, provider and model per step, from the run log, with "€0.00" stated explicitly. The per-run token and call numbers in the AI Disclosure come from this log.

### 7.4 Data model (SQLite)
- **Project**: id, name, idea, segments, privacy mode, created_at.
- **Hypothesis**: id, project_id, code (H1…), statement, type, k_threshold, falsify_text, prior_confidence, locked_at, version, history.
- **Interview**: id, project_id, pseudonym, segment, relationship, date, language, consent_at, source_type, status, content_hash, audio_deleted_at.
- **Turn**: id, interview_id, idx, speaker, start_s, end_s, text_pseudo.
- **PiiMap**: interview_id, placeholder, original. Local only, never sent to models or exported.
- **EvidenceCard**: id, interview_id, turn_ids, quote, char_span, hypothesis_id, stance, level, kinds, rationale, confidence, model, prompt_version, second_opinion {model, level, stance, agrees}, founder_status (pending / accepted / rejected / edited), founder_reason, edits.
- **CoachingNote**: id, interview_id, kind, turn_ids, quote, suggestion.
- **Verdict**: hypothesis_id, snapshot_at, founder_blind {verdict, confidence, at}, agent {verdict, counts, warnings, narrative, cited_cards}, steelman {text, cited_cards}, founder_response, founder_final {verdict, confidence, at}.
- **Decision**: id, project_id, choice, rationale, at, tripwires [{hypothesis_id, stance, min_level, text, status, triggered_by}].
- **Challenge**: card_id, founder_text, outcome, agent_text, cited_turns, at.
- **Action**: id, kind (email_draft / share_report), payload, status (pending / approved / rejected / exported), decided_at.
- **RunLog**: step, provider, model, prompt_version, tokens_in, tokens_out, latency_ms, cache_hit, fallback_from, interview_id, at.

### 7.5 System shape
- **Backend:** Python 3.12, FastAPI, LangGraph, Presidio, rapidfuzz, faster-whisper (local path) and SQLite. Server-sent events carry progress.
- **Frontend:** Next.js (App Router, TypeScript), with an English/French dictionary. Accessibility target is WCAG 2.2 AA: full keyboard use, stance shown with icon and text and never colour alone, and reduced-motion support.
- **Local:** `docker compose up` (backend, frontend, Ollama) or a documented no-Docker path. This is what makes airplane mode work.
- **Hosted demo:** frontend on Vercel Hobby, backend in a free Hugging Face Space (Docker, CPU).
  - Each browser session gets its own sandbox copy of the demo project, deleted after 24 hours.
  - **The hosted demo runs on synthetic data only.** Uploading is disabled there. Visitors can explore the precomputed Fournil project for free. They can also run the live pipeline on one of 3 extra bundled synthetic interviews (about 10K tokens each), and then redo the verdict flow with that new evidence.
  - Real interviews are a **local-install** feature. This keeps real personal data and its pseudonym mapping off public servers.
  - Live runs are capped at one interview per session on the team's key. A BYO free Groq key removes the cap; it is stored only in the browser, sent as a per-request header, and never logged.
  - Expected load: a few judges, each spending about 10K tokens, fits well inside a free daily quota.
  - A free Space may sleep and take a while to wake up. The README says so.
- **Reuse from Rohan's public repos,** where it genuinely fits, each declared in `docs/REUSE.md`:
  - The Groq/Ollama provider-fallback pattern (Lenny-Growth-Assistant)
  - The verify-and-surface-conflicts approach (Corroborate)
  - Conversation fact extraction (continuum)
  - The agent-proposes / human-approves board (floor)
  - The policy-in-code gate (Tally)

---

## 8. Synthetic data, evals and the time-saved study

### 8.1 Demo dataset: "Fournil"
A fictional startup that helps independent French bakeries forecast daily bread demand to cut unsold waste. It is relatable to a Paris jury and works in both French and English.
- **8 interviews** with fictional bakers, **7 in English and 1 in French**. The French one is kept only to prove bilingual support and to run the cross-language eval; Claude checks its ground-truth labels, since Rohan doesn't read French. Each interview is 10–15 minutes.
  - **Scripts:** drafted with LLM help (declared).
  - **Audio:** voiced with an **open-weight text-to-speech model** (for example Kokoro-82M or Piper), using a distinct voice per interviewee. That way the audio path is real even with a solo team. Rohan may voice the interviewer.
  - The TTS tools are used only to build the dataset, not at runtime, and they are declared in the AI Disclosure.
- **Planted truths:**
  - **H1** (unsold bread is a costly daily pain) is **Supported**, by L4/L5 evidence from several interviewees.
  - **H2** (bakers would pay €30/month) **sounds** validated but isn't. It has 6 supporting cards from 3 interviewees, all at L0/L1 (compliments and hypotheticals), and 2 of those 3 interviewees are tagged friend/family. There is at most one L3 card either way.
    The expected verdict is **Not enough evidence**, and the bias mirror flags the friends share among supporters (§5.4). This is the compliment trap and the centrepiece of the demo.
  - **H3** (the owner decides orders) is **Contradicted**: in several bakeries, the head baker or the franchise decides.
  - At least 3 leading questions, 2 pitching moments and 2 missed follow-ups. One is a baker mentioning an amount thrown away per day, and the interviewer moves on.
- **Ground truth** in YAML: expected cards (quote span, hypothesis, stance, level), coaching notes and verdicts.

### 8.2 Eval harness
- `make eval` runs the pipeline on the dataset. It reports:
  - **Pre-filter fabrication rate**: how many quotes the grounding check rejected.
  - **Extraction**: recall and precision against ground truth, matched by span overlap.
  - **Level accuracy**: exact match, and within one level.
  - **Stance accuracy.**
  - **Verdict accuracy.**
  - **Coaching recall.**
  - **Tokens, calls and latency** per interview.
- It runs per model profile: Groq strong, local 8B and local 4B. The README gets a **frugality table**, such as "the 4B laptop model keeps X% of the large model's recall at 0 network calls".
- **CI:** unit and pipeline tests use recorded LLM fixtures and run on every push. The live eval **is not run in CI**, so it can't eat into the hosted demo's quota. The team runs it locally, and the result files are committed with their date and model versions. That makes the README scorecard reproducible.

### 8.3 Time-saved and "thinking time" study
- **Participants:** 4–6 students, including founders where possible.
- **Task:** given the hypotheses and the Fournil transcripts, produce a verdict per hypothesis with supporting quotes and a decision.
- **Design:** between-subjects. Half work manually (transcripts plus a spreadsheet), half use Verbatim.
- **Measured:**
  - Time on task.
  - Verdict accuracy against the planted truths.
  - Traps caught: the compliment trap and the friends skew.
  - Confidence.
  - **Thinking-time share**: time spent on verdict and decision screens versus ingestion and review. For the agent group this comes from local app timing. For the manual group it comes from observation and self-report.
- **Report:** medians, with honest small-sample caveats. Also give a clearly labelled extrapolation to full-length interviews (per interview-minute).

---

## 9. Demo video (3 minutes): outline

1. **0:00–0:15 Hook.** "'Great idea, I'd totally pay for that.' Is that evidence?"
2. **0:15–0:35 Setup.** Fournil's hypotheses, pre-registered with thresholds. The question linter fixes one leading question.
3. **0:35–1:05 Processing.** Upload 6 interviews (sped up). Show the progress bar, the cost meter, and the cards with quotes. Click a card to jump to the transcript at that timestamp.
4. **1:05–1:50 The Reveal.**
   - The founder's blind call on H2 is "Supported, 80%".
   - The agent says "Not enough evidence": 5 of 6 positive signals are hypotheticals or compliments, and nobody pays for anything today.
   - Steelman the No appears.
   - The bias mirror notes that "2 of the 3 people cheering for H2 are friends or family".
   - The founder answers the steelman and changes the call.
5. **1:50–2:15 Coaching.** A missed follow-up (bread thrown away per day). The founder challenges a card and the agent upholds it, with quotes.
6. **2:15–2:35 Decision.** "Test more", with a tripwire. Show the next-interview plan, and follow-up drafts waiting in the approval queue, with nothing sent.
7. **2:35–2:50 Airplane mode.** Turn Wi-Fi off and run the same step on a local model: €0.00.
8. **2:50–3:00 Results.** The study numbers and the eval scorecard, then the tagline.

---

## 10. Submission deliverables

| Devpost item | Where it comes from |
|---|---|
| Project page (English) | README story plus screenshots. French summary included. |
| ≤ 3-minute video | §9, recorded by the team, uploaded to YouTube |
| Free test access | Hosted demo (no signup) plus one-command local install |
| Public repo + install | GitHub repo: README quickstart, `docker compose`, no-Docker path, `.env.example` with no secrets |
| Architecture diagram | Excalidraw (it's on the resource list) plus Mermaid in the README. It shows the pipeline, the checkpoints as interrupts and the provider routing. |
| AI Disclosure Statement | `docs/AI_DISCLOSURE.md`: every runtime model, provider, role, plan, and tokens/calls per run (from the run log), plus AI-assisted building (Claude Code for code and docs; any LLM used to draft synthetic scripts) |
| Time-Saved Report | `docs/TIME_SAVED.md`, from §8.3 |
| Human Judgment section | `docs/HUMAN_JUDGMENT.md`: a table of what the agent does, what the human decides, and why, per checkpoint |
| Responsible AI section | `docs/RESPONSIBLE_AI.md`: data, consent, PII handling, privacy modes, known limitations, bias, and failure cases taken from eval failures |
| Reuse declaration | `docs/REUSE.md` |

---

## 11. Timeline

All dates are 2026.
- **Nov 11–15 (before kickoff, no project code):**
  - Approve this design and write the plan.
  - **Recruit at least one teammate.** This is mandatory.
  - Recruit study participants.
  - Create Groq, Hugging Face and Vercel accounts and verify the current free-tier models and limits.
- **Nov 16–22:**
  - Repo, data model, transcript ingestion and pseudonymization.
  - Extraction plus grounding, and the strength ladder.
  - Fournil scripts and ground truth.
  - Eval harness skeleton.
- **Nov 23–29:**
  - Evidence board and card review.
  - Verdict engine, then blind verdict and reveal, Steelman the No, and the bias mirror.
  - Audio path and speaker check.
  - Generate the Fournil audio with open-weight TTS.
- **Nov 30–Dec 6:**
  - Coaching, decision and tripwires, next-interview plan, approval queue and export.
  - Report and language bank.
  - Cost meter, trace and second opinion.
  - Local mode and airplane mode.
- **Dec 7–11:**
  - Run and tune the evals.
  - Study sessions.
  - Deploy the hosted demo.
  - Accessibility pass.
- **Dec 12–16:** docs, diagram, disclosure, and video recording and editing.
- **Dec 17:** submit. Dec 18 is buffer only; the deadline is 17:00 Paris, which is 21:30 IST.

---

## 12. Left to the builder

- Exact Groq and Ollama model choices per role, from the lists available at build time.
- Library choices for structured output, the ffmpeg wrapper and the frontend components.
- Visual design. The direction is calm and editorial, like an "evidence dossier", not a chatbot. The verdict screen should feel like a focused, quiet moment.
- Prompt wording, provided it follows §5 and §7.
- Exact windowing, overlap and the thresholds marked as config defaults.
- How much of each listed repo to actually reuse.
- Whether LangGraph's checkpointer uses its own SQLite file or shares the app database.

---

## 13. Calls made without the founder (Rohan), for review

- The concept and the name "Verbatim".
- "Fournil" (French bakeries) as the demo startup.
- The stack (Python/FastAPI/LangGraph plus Next.js, SQLite, Groq then Ollama), and the hosting (Vercel plus a Hugging Face Space).
- The ladder weights and verdict thresholds in §5.2–5.3.
- That the app never sends email itself and only exports approved drafts.
- That the hosted demo is a 24-hour per-browser sandbox with no accounts.
- That the docs are in English with a French summary.
- The demo opens on the compliment trap (§9), which uses Blind verdict, Steelman the No and Bias mirror together.
- The agent verdict uses the model's original grades minus rejected cards, and is frozen at the blind call. Founder re-tags show up as a separate "with your edits" figure. New evidence starts a new blind round (§5.3).
- The bias mirror's friends metric counts all supporters; the verdict warning counts only strong support (§5.4).
- The original quote is always the evidence. Translations are shown only as labelled extras (§5.8).
- The hosted demo is synthetic-only, with one capped live interview per session. Real data stays with the local install (§7.5).
- Live evals run locally, not in CI (§8.2).

**Resolved with Rohan (2026-11-11):**
- He is solo and does not speak French, so the dataset is mostly English (7 English, 1 French) and voiced with open-weight TTS. A French UI is now a Could.
- A teammate is still mandatory under the rules.
- No project code is written before 2026-11-16. Rohan suggested coding now without committing, but that would still break the "created during the submission period" rule, so it was declined.
- The pre-kickoff work is the implementation plan.
