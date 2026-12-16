# Reuse Declaration

## Reused from earlier repos

- **Groq → Ollama privacy-aware fallback pattern:** Adapted conceptually from `rohanjain1648/Lenny-Growth-Assistant` (OpenAI-compatible client initialization with provider fallback chain), re-implemented from scratch in `backend/verbatim/llm/providers.py`, `backend/verbatim/llm/client.py`, and `backend/verbatim/llm/scheduler.py` with token-bucket rate-limit header parsing, SQLite LLM caching, and strict `trains_on_inputs` privacy filtering.

## Pre-kickoff work (written before 2026-11-16)

- 2026-11-11: Specification (`docs/superpowers/specs/2026-11-11-verbatim-design.md`), implementation plan (`docs/superpowers/plans/2026-11-11-verbatim.md`), and repository bootstrap through Task 14.
