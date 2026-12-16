# Backend dev notes

Pseudonymization needs two spaCy models (not on PyPI). After `uv pip install -e ".[dev]"`, run:

    .venv\Scripts\python -m spacy download en_core_web_md
    .venv\Scripts\python -m spacy download fr_core_news_md

On this machine set the D: cache env vars first (UV_CACHE_DIR, UV_LINK_MODE=copy, TEMP, TMP).
