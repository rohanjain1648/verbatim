"""Application settings and evidence-scoring thresholds.

Every threshold lives here so the verdict logic never hides a magic number.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Thresholds(BaseModel):
    # Evidence level (L0..L5) -> weight.
    level_weights: dict[int, float] = Field(
        default_factory=lambda: {5: 5.0, 4: 4.0, 3: 3.0, 2: 1.0, 1: 0.5, 0: 0.0}
    )
    strong_level: int = 3
    min_strong_interviewees: int = 3
    support_ratio: float = 2.0

    # Bias warnings.
    friends_strong_warning: float = 0.5
    segment_warning: float = 0.7
    small_n: int = 5
    asym_gap: float = 0.30
    asym_min_each: int = 5
    friends_supporters: float = 0.5
    talk_ratio_warning: float = 0.30

    # Quote verification and transcript windowing.
    fuzzy_min: int = 90
    window_tokens: int = 2500
    window_overlap_tokens: int = 200

    # Second-opinion pass.
    second_opinion_conf: float = 0.6
    second_opinion_cap: float = 0.2

    interview_token_budget: int = 15000

    # Hosted mode limits.
    hosted_live_cap: int = 1
    sandbox_ttl_hours: int = 24


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="VERBATIM_",
        env_file=".env",
        env_nested_delimiter="__",
        env_ignore_empty=True,
        extra="ignore",
    )

    mode: Literal["local", "hosted"] = "local"
    db_path: Path = Path("data/verbatim.db")
    demo_seed_path: Path = Path("data/demo_seed.db")
    sandboxes_dir: Path = Path("data/sandboxes")
    # LangGraph checkpoints of the per-interview graph (paused speaker checks, failed steps).
    checkpoint_db_path: Path = Path("data/checkpoints.db")
    # Uploaded audio waits here until it is transcribed (then deleted unless keep_audio).
    uploads_dir: Path = Path("data/uploads")
    extras_dir: Path = Path("data/fournil/extra")
    groq_api_key: SecretStr | None = None
    ollama_base_url: str = "http://localhost:11434/v1"
    privacy_mode: Literal["standard", "sensitive"] = "standard"
    groq_zdr_confirmed: bool = False
    # Never applies to interview content; only to non-personal text (e.g. generic prompts).
    allow_training_providers_for_non_personal: bool = False
    interviewer_name: str | None = None
    keep_audio: bool = False
    # faster-whisper model for local transcription (VERBATIM_WHISPER_LOCAL_MODEL). "small" runs
    # on modest laptops; use "large-v3-turbo" on a 16 GB machine for noticeably better accuracy.
    whisper_local_model: str = "small"
    # Browser origins allowed to call the API (VERBATIM_CORS_ORIGINS='["https://x.app"]').
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    # Optional regex for preview deployments, e.g. r"https://verbatim-.*\.vercel\.app".
    cors_origin_regex: str | None = None
    t: Thresholds = Field(default_factory=Thresholds)


@lru_cache
def get_settings() -> Settings:
    return Settings()
