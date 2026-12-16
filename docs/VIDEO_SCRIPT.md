# 3-Minute Demo Video Script (`≤ 3:00`)

## 0:00 – 0:30 · The Founder's Compliment Trap (Problem)
- **Visual:** Title card: *Verbatim — Customer Discovery Evidence Dossier (€0.00, 0 fabricated quotes)*. Cut to a founder looking at 8 bakery interview transcripts for *Fournil* (daily bread-demand forecasting for French bakeries).
- **Narration:** "Founders don't fail because they skip customer interviews—they fail because friends tell them 'I love the idea, I'd totally pay €30 a month,' and generic AI summarizers count those compliments as validation. We built Verbatim: an open-weight, free-tier discovery agent where LLMs only read and draft prose, deterministic Python computes every score and verdict, and human checkpoints guard every decision."

## 0:30 – 1:10 · Pre-Registration, Consent, Pseudonymization & Grounded Extraction
- **Visual:** Open `/p/1/hypotheses` showing locked `H1` (waste pain), `H2` (€30/mo WTP), and `H3` (owner sets daily quantities). Switch to `/p/1/interviews` showing the Consent Gate and `/p/1/board`. Open the Transcript Drawer on a card from `interview_08` (French) and click *Translate*.
- **Narration:** "Before the first interview finishes, hypotheses lock—any later edit is versioned as a goalpost move. Transcripts and audio pass through Presidio and spaCy locally so real names and French phone numbers become `[PERSON_1]` before any model call. Every extracted quote is verified character-for-character against the interviewee's turns, graded `L0` Compliment to `L5` Commitment, and cross-checked by a second model family on borderline `L2/L3` cards. French quotes stay in French as evidence; translations are explicitly labelled `Machine translation (not evidence)`."

## 1:10 – 2:10 · The Hero Moment: Blind Verdict, Compliment Trap, Bias Mirror & Steelman Gate
- **Visual:** Navigate to `/p/1/verdict/2` (`H2`: *Bakery owners would pay €30/month*). Show that no agent data is in the DOM or network payload. Select `Supported` at `80%` confidence and click **Lock in my call**.
- **Visual (Reveal):** The screen reveals the deterministic agent verdict: **`Not enough evidence`** (with the computed counts table from the seeded run). The Bias Mirror highlights: *"2 of the 3 people cheering for H2 are friends or family — worth a second look."*
- **Visual (Steelman Gate):** Select `Supported` as the final verdict without typing an answer and click **Save final verdict**. The server returns HTTP 422: *"Answer the Steelman the No before marking this Supported"*.
- **Narration:** "Here is the Compliment Trap on H2. Six cards support H2, so a founder locks in 'Supported' at 80% confidence. Only after the blind call does the server reveal the deterministic verdict: *Not enough evidence*. All six supporting quotes were `L0` compliments or `L1` hypotheticals, and the Bias Mirror notes that 2 of the 3 cheerleaders are friends or family. If the founder still insists on marking H2 Supported, the server blocks the save until they write a response to *Steelman the No*."

## 2:10 – 2:40 · Decisions with Tripwires, Approval Queue & PII-Gated Report
- **Visual:** Open `/p/1/decision`, record a `pivot` decision with a tripwire on `H2`, then show `/p/1/actions` (approval-gated `.eml` export) and `/p/1/report` (Customer Language Bank). Point to the top bar's Cost Meter (`€0.00` and the real token count).
- **Narration:** "Next, the founder logs a decision with structured tripwires that automatically reopen if a future interview crosses the threshold. Follow-up emails and shared reports wait in an approval queue—Verbatim has zero email-sending code and blocks report exports if Presidio detects any leaked PII."

## 2:40 – 3:00 · Evaluation, Frugality & Airplane Mode
- **Visual:** Show `evals/results/FRUGALITY.md` with the numbers from your latest real `make eval` run, and the terminal output of `make airplane-check`.
- **Narration:** "Every quote on the board was found verbatim in the transcript. Verbatim runs free — on Groq's free tier or fully offline with Ollama. [Read the measured recall and token numbers from FRUGALITY.md.] Thank you."
