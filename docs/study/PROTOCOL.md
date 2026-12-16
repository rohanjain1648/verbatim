# Between-Subjects Time-Saved & Decision-Quality Study Protocol (Spec §8.3)

## 1. Objective

Measure how much grunt synthesis time Verbatim saves across a 6-interview customer-discovery batch and whether it shifts founder time from low-leverage transcript copying ("grunt work") toward high-leverage hypothesis evaluation ("judgment time").

## 2. Design & Participants

- **Design:** Between-subjects (`n = 6` participants total: 3 in Condition A *Manual Spreadsheet*, 3 in Condition B *Verbatim*).
- **Materials:** Six Fournil interview transcripts (`interview_01..06`, ~11 minutes / ~1,650 words each) and the three pre-registered hypotheses (`H1`, `H2`, `H3`).
- **Task:** Extract supporting and contradicting quotes for `H1`, `H2`, and `H3`, grade each quote's evidence strength (`L0..L5`), reach a verdict on each hypothesis, and write a 1-paragraph rationale for what to do next.

## 3. Participant Consent Text

> "You are participating in a short usability and timing study comparing two workflows for analysing synthetic customer-discovery interviews. No personal data or audio of you is recorded; we only log task-completion timestamps, your worksheet/verdict outputs, and screen-dwell telemetry inside the app. You may stop at any time."

## 4. Timing Method

1. **Condition A (Manual):** Participants receive `docs/study/manual_template.csv` and the 6 transcripts. A stopwatch records time spent reading/copying quotes (`grunt_s`) vs. writing verdicts and the decision (`judgment_s`).
2. **Condition B (Verbatim):** Participants review the extracted cards on the Evidence Board, run the Blind Verdict + Steelman flow on `H1..H3`, and record a Decision with tripwires. Screen-level dwell times are logged automatically via `POST /api/telemetry` and summarised via `GET /api/projects/{pid}/thinking-time` (`judgment_s` on `verdict` + `decision`; `grunt_s` on `interviews` + `board`).
