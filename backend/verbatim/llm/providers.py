"""Provider registry and privacy routing (spec sections 7.3 and constraints).

Interview content is never routed to a provider that trains on its inputs. That rule
lives in `allowed_chain` and is enforced before any network call.
"""

import os
from dataclasses import dataclass
from typing import Literal

Role = Literal["strong", "fast", "second"]
Content = Literal["interview", "non_personal"]
PrivacyMode = Literal["standard", "sensitive"]

ROLES: tuple[Role, ...] = ("strong", "fast", "second")

# Default model ids, one place to change them. The `second` role is always a different
# model family than `strong` within a provider (second opinions must not share blind spots).
MODEL_IDS: dict[str, dict[Role, str]] = {
    "groq": {
        "strong": "openai/gpt-oss-120b",
        "fast": "llama-3.1-8b-instant",
        "second": "qwen/qwen3-32b",
    },
    "ollama": {
        "strong": "qwen3:8b",
        "fast": "llama3.2:3b",
        "second": "gemma3:4b",
    },
    "gemini": {
        "strong": "gemini-2.5-flash",
        "fast": "gemini-2.5-flash-lite",
        "second": "gemma-3-27b-it",
    },
    "mistral": {
        "strong": "mistral-small-latest",
        "fast": "ministral-8b-latest",
        "second": "open-mistral-nemo",  # Mistral hosts no other family
    },
    "openrouter": {
        "strong": "meta-llama/llama-3.3-70b-instruct:free",
        "fast": "meta-llama/llama-3.2-3b-instruct:free",
        "second": "google/gemma-3-27b-it:free",
    },
}


# Model family -> substrings of the model ids that belong to it (matched case-insensitively).
_FAMILY_MARKERS: dict[str, tuple[str, ...]] = {
    "gpt-oss": ("gpt-oss",),
    "llama": ("llama",),
    "qwen": ("qwen",),
    "gemma": ("gemma",),
    "mistral": ("mistral", "ministral"),
}


def family(model_id: str) -> str:
    """The model family of `model_id`: gpt-oss, llama, qwen, gemma or mistral.

    A model id that matches none of them is its own family (the id itself), so two unknown
    ids only count as the same family when they are the same id.
    """
    lowered = model_id.lower()
    for name, markers in _FAMILY_MARKERS.items():
        if any(marker in lowered for marker in markers):
            return name
    return model_id


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    base_url: str
    trains_on_inputs: bool
    zero_retention: bool
    models: dict[Role, list[str]]
    json_mode: bool = True  # accepts response_format={"type": "json_object"}


def _models(provider: str) -> dict[Role, list[str]]:
    return {role: [model] for role, model in MODEL_IDS[provider].items()}


REGISTRY: dict[str, ProviderSpec] = {
    "groq": ProviderSpec(
        name="groq",
        base_url="https://api.groq.com/openai/v1",
        trains_on_inputs=False,
        zero_retention=False,
        models=_models("groq"),
    ),
    "ollama": ProviderSpec(
        name="ollama",
        base_url="http://localhost:11434/v1",  # the client uses Settings.ollama_base_url
        trains_on_inputs=False,
        zero_retention=True,
        models=_models("ollama"),
    ),
    "gemini": ProviderSpec(
        name="gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        trains_on_inputs=True,
        zero_retention=False,
        models=_models("gemini"),
    ),
    "mistral": ProviderSpec(
        name="mistral",
        base_url="https://api.mistral.ai/v1",
        trains_on_inputs=True,
        zero_retention=False,
        models=_models("mistral"),
    ),
    "openrouter": ProviderSpec(
        name="openrouter",
        base_url="https://openrouter.ai/api/v1",
        trains_on_inputs=True,
        zero_retention=False,
        models=_models("openrouter"),
        json_mode=False,  # support varies by routed model; rely on prompt + repair instead
    ),
}


def allowed_chain(
    role: Role,
    privacy_mode: PrivacyMode,
    groq_zdr_confirmed: bool,
    content: Content,
    allow_training_for_non_personal: bool = False,
) -> list[tuple[str, str]]:
    """Ordered (provider, model) pairs that may receive this content.

    - standard: Groq, then Ollama.
    - sensitive: Ollama only; Groq (then Ollama) only when zero data retention is confirmed.
    - non-personal content may additionally use training providers, but only in standard
      mode and only when `allow_training_for_non_personal` is set.
    - interview content never includes a `trains_on_inputs` provider, whatever the flags.

    Fails closed: an unrecognised `privacy_mode` or `content` (a typo, different case,
    stray whitespace) raises ValueError instead of silently falling into a weaker chain.
    """
    if privacy_mode not in ("standard", "sensitive"):
        raise ValueError(f"unknown privacy_mode: {privacy_mode!r}")
    if content not in ("interview", "non_personal"):
        raise ValueError(f"unknown content kind: {content!r}")
    if os.environ.get("VERBATIM_OFFLINE", "").strip().lower() in ("1", "true", "yes"):
        return [("ollama", model) for model in REGISTRY["ollama"].models[role]]
    providers: list[str]
    if privacy_mode == "sensitive":
        providers = ["groq", "ollama"] if groq_zdr_confirmed else ["ollama"]
    else:
        providers = ["groq", "ollama"]
    if content == "non_personal" and allow_training_for_non_personal and (
        privacy_mode == "standard"
    ):
        providers += [name for name, spec in REGISTRY.items() if spec.trains_on_inputs]
    if content == "interview":
        providers = [p for p in providers if not REGISTRY[p].trains_on_inputs]
    return [(p, model) for p in providers for model in REGISTRY[p].models[role]]
