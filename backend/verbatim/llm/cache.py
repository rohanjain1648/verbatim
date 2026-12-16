"""Content-addressed LLM response cache backed by the `LlmCache` table (spec section 7.1)."""

import hashlib
import json
from typing import Any

from sqlalchemy import Engine
from sqlmodel import Session

from verbatim.models import LlmCache


def cache_key(step: str, prompt_version: str, model: str, variables: dict[str, Any]) -> str:
    """sha256 over canonical JSON of the step, prompt version, model and prompt variables."""
    canonical = json.dumps(
        {"step": step, "prompt_version": prompt_version, "model": model, "variables": variables},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class Cache:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get(self, key: str) -> dict[str, Any] | None:
        with Session(self._engine) as session:
            row = session.get(LlmCache, key)
            return dict(row.value_json) if row is not None else None

    def put(self, key: str, value: dict[str, Any]) -> None:
        with Session(self._engine) as session:
            session.merge(LlmCache(key=key, value_json=value))
            session.commit()
