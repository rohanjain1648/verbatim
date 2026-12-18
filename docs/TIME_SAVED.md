# Time-Saved Report

> **Status: estimate, not a measurement.** The figures below come from counted inputs (transcript length, number of evidence quotes) and stated speed assumptions. The arithmetic is shown so you can check or change any assumption. A timed study is planned (`docs/study/PROTOCOL.md`); its results will replace this estimate in `docs/study/results.csv`.

## Summary

For a batch of **6 customer interviews checked against 3 hypotheses**, we estimate:

| | Manual spreadsheet | With Verbatim |
|---|---:|---:|
| Reading, copying and counting ("grunt work") | about **2 h** | about **20 min** |
| Extra thinking steps Verbatim adds (steelman, reviewing the reveal) | — | about **+8 min** |
| **Net time saved** | | **about 1.5 h (range 1 h 10 min to 2 h 10 min)** |

That is roughly **15 minutes saved per interview**, with grunt work cut by an estimated **80–90%**. Verbatim does not try to shorten the founder's judgment time. It adds a little on purpose: a blind call and a written "Steelman the No" before a hypothesis can be marked Supported.

## The task

A founder has run 6 discovery interviews and has 3 written hypotheses. They need to:

1. find every quote that supports or contradicts each hypothesis,
2. grade each quote's strength (compliment, opinion, past behaviour, money spent, and so on),
3. count the strong evidence per hypothesis and reach a verdict,
4. decide what to do next.

Step 4 takes the same thinking with or without Verbatim, so it is not counted as a saving. The estimate covers steps 1–3.

## Before and after

| Stage | Before (manual spreadsheet) | After (Verbatim) |
|---|---|---|
| **Read the transcripts** | Read all 6 transcripts closely (9,487 words) looking for evidence | Not needed up front: the agent extracts candidate quotes while the founder does something else |
| **Record quotes** | Copy each quote into a spreadsheet (`docs/study/manual_template.csv`) and tag hypothesis, stance and level | Review each extracted card once: accept, reject with a reason, or retag. Every quote is already checked word-for-word against the transcript |
| **Count and decide** | Count rows by level and distinct strong interviewees for each hypothesis, by hand | Counting is done in Python. The founder makes a blind call first, then sees the computed verdict, the Bias Mirror and the Steelman prompt |
| **Personal data** | Remove names and phone numbers by hand before sharing or pasting into an AI tool (not counted below) | Done automatically on the machine before any model sees the text (`[PERSON_1]`, `[PHONE_1]`) |

## How the numbers are built

### Counted inputs

| Input | Value | Source |
|---|---:|---|
| Interviews in the batch | 6 | `interview_01`–`interview_06`, the study batch in `docs/study/PROTOCOL.md` |
| Words in those transcripts | 9,487 | counted from `data/fournil/transcripts/*.vtt` (1,557–1,636 words each) |
| Evidence quotes planted in them | 16 | `data/fournil/ground_truth.yaml` |
| Hypotheses | 3 | `data/fournil/project.yaml` |

The 16 planted quotes are the minimum a careful reader must find. In practice an analyst records more candidates, and the agent extracts more cards. We have not yet measured how many, so the estimate uses three scenarios: **16, 32 and 48 quotes**.

### Assumptions

| Assumption | Fast | Typical | Slow | Basis |
|---|---:|---:|---:|---|
| Close reading speed (words per minute) | 150 | 125 | 100 | About half the 238 wpm average for silent non-fiction reading (Brysbaert, 2019), because the reader stops to judge and mark evidence |
| Copy and tag one quote in a spreadsheet | 45 s | 60 s | 90 s | Find the span, paste it, fill 4 columns |
| Count evidence for one hypothesis | 3 min | 4 min | 5 min | Filter rows, count by level, count distinct strong interviewees |
| Review one Verbatim card | 20 s | 30 s | 40 s | Read the quote, sometimes open the transcript, click accept, reject or retag |
| Upload one interview with consent | 30 s | 45 s | 60 s | Pick the file and tick the consent box |
| Extra judgment steps (whole batch) | 5 min | 8 min | 12 min | Steelman answer, reading the reveal and the Bias Mirror |

Each scenario pairs one person's speed with one quote count. Scenario A is a fast person with 16 quotes, B is typical with 32, and C is slow with 48.

### Arithmetic

**Manual spreadsheet**

| | A | B | C |
|---|---:|---:|---:|
| Reading: 9,487 words ÷ wpm | 63 min | 76 min | 95 min |
| Copying: quotes × time per quote | 16 × 45 s = 12 min | 32 × 60 s = 32 min | 48 × 90 s = 72 min |
| Counting: 3 hypotheses × time each | 9 min | 12 min | 15 min |
| **Grunt total** | **84 min** | **120 min** | **182 min** |

**With Verbatim**

| | A | B | C |
|---|---:|---:|---:|
| Upload: 6 × time each | 3 min | 4.5 min | 6 min |
| Card review: cards × time per card | 16 × 20 s = 5 min | 32 × 30 s = 16 min | 48 × 40 s = 32 min |
| Counting | 0 (computed) | 0 (computed) | 0 (computed) |
| **Grunt total** | **8 min** | **20.5 min** | **38 min** |

**Saving**

| | A | B | C |
|---|---:|---:|---:|
| Grunt time saved | 76 min (90%) | 99.5 min (83%) | 144 min (79%) |
| Minus extra judgment time | −5 min | −8 min | −12 min |
| **Net time saved** | **71 min** | **91.5 min** | **132 min** |
| Net saved per interview | 12 min | 15 min | 22 min |

## What the estimate leaves out

- **Machine processing time.** The pipeline runs without the founder watching, so it is not counted as founder time. It is still waiting time, and it has not been measured yet; on Groq's free tier, rate limits set how fast it goes.
- **Audio.** Both workflows start from text transcripts. If the founder starts from recordings, Verbatim transcribes them on the machine, and the manual workflow would need a separate transcription step. That would make the saving larger.
- **Manual personal-data removal.** Only needed if the founder shares transcripts or pastes them into a cloud AI tool. Not counted.
- **Learning the tool.** The first session with Verbatim will be slower than the scenarios above.
- **Quality.** The estimate is about time only. It does not count the cost of a wrong verdict. For example, the Fournil data hides a "Compliment Trap" on H2: 6 friendly compliments (levels L0–L1) from 3 people, against one strong contradicting quote.

## How it will be measured

The planned study (`docs/study/PROTOCOL.md`) times 6 people: 3 using the manual spreadsheet, 3 using Verbatim. Each person works on the same 6 interviews.

- **Manual group:** a stopwatch splits reading and copying time (`grunt_s`) from verdict and decision time (`judgment_s`).
- **Verbatim group:** the app logs time per screen and reports the split at `GET /api/projects/{pid}/thinking-time`. It counts the Interviews and Evidence Board screens as grunt work, and the Verdict and Decision screens as judgment.

Results go in `docs/study/results.csv`. When they exist, this page will report the measured numbers instead of the estimate.
