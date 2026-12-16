---
title: Verbatim
emoji: 🥖
colorFrom: yellow
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
license: mit
---

# Verbatim — Customer Discovery Evidence Dossier (Hosted Backend)

This Hugging Face Space hosts the FastAPI + LangGraph backend of **Verbatim** in per-session sandbox mode (`VERBATIM_MODE=hosted`).

- Every visitor receives an isolated SQLite copy of `data/demo_seed.db` (the 8-interview Fournil dataset, including pre-warmed LLM cache entries so browsing costs 0 tokens).
- Each browser session may trigger 1 live run on `extra_1..3.vtt` using the shared free-tier Groq key (`VERBATIM_GROQ_API_KEY` Space secret), or unlimited runs with a bring-your-own free Groq key (`X-Groq-Key`, held in memory for that request only).
- Uploads of personal interview files are disabled on the public demo; run `docker compose up` locally for sensitive or offline interviews.
