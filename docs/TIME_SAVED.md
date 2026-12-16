# Time Saved & Thinking-Time Shift

> **Status: study planned, no results yet.** The protocol is in `docs/study/PROTOCOL.md`; sessions are logged in `docs/study/results.csv` (currently headers only). Verbatim measures thinking-time share live via `GET /api/projects/{pid}/thinking-time` (`judgment_s / (judgment_s + grunt_s)`). No timing figure in this repository is claimed until real sessions are recorded.

## 1. Before vs. After Workflow

| Stage | Manual Workflow (Before) | Verbatim Workflow (After) |
|---|---|---|
| **1. Transcript cleanup & PII** | Manually strip names/phones before pasting into docs or cloud LLMs | Automated Presidio + spaCy pseudonymization (`[PERSON_1]`, `[PHONE_1]`) in pipeline |
| **2. Quote extraction & verification** | Re-read 6 transcripts (~10,000 words), copy-paste quotes into `manual_template.csv`, tag `H1..H3` | Windowed extraction + deterministic `ground_quote` span check; founder reviews "deciding first" board |
| **3. Verdict & bias check** | Count rows by hand; easy to get fooled by 6 enthusiastic `L0/L1` friend compliments on `H2` | Blind verdict -> deterministic `compute_verdict` reveal -> `Steelman the No` -> Bias Mirror |

