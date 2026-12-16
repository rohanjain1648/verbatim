import pytest

from verbatim.llm.providers import REGISTRY, allowed_chain, family


def test_interview_content_never_routes_to_training_providers():
    chain = allowed_chain("strong", "standard", False, "interview")
    assert {p for p, _ in chain} <= {"groq", "ollama"}


def test_interview_content_ignores_the_non_personal_training_flag():
    chain = allowed_chain(
        "strong", "standard", False, "interview", allow_training_for_non_personal=True
    )
    assert {p for p, _ in chain} == {"groq", "ollama"}


def test_sensitive_mode_is_ollama_only_without_zdr():
    assert {p for p, _ in allowed_chain("strong", "sensitive", False, "interview")} == {"ollama"}


def test_sensitive_mode_allows_groq_with_zdr():
    chain = allowed_chain("strong", "sensitive", True, "interview")
    assert [p for p, _ in chain] == ["groq", "ollama"]


def test_standard_chain_is_groq_then_ollama_with_registry_models():
    assert allowed_chain("fast", "standard", False, "interview") == [
        ("groq", "llama-3.1-8b-instant"),
        ("ollama", "llama3.2:3b"),
    ]
    assert allowed_chain("strong", "standard", False, "interview")[0] == (
        "groq",
        "openai/gpt-oss-120b",
    )


def test_non_personal_content_excludes_training_providers_by_default():
    chain = allowed_chain("strong", "standard", False, "non_personal")
    assert {p for p, _ in chain} == {"groq", "ollama"}


def test_non_personal_content_may_add_training_providers_when_flag_is_on():
    chain = allowed_chain(
        "strong", "standard", False, "non_personal", allow_training_for_non_personal=True
    )
    providers = [p for p, _ in chain]
    assert providers[:2] == ["groq", "ollama"]
    assert set(providers) - {"groq", "ollama"} == {"gemini", "mistral", "openrouter"}
    assert all(REGISTRY[p].trains_on_inputs for p in providers[2:])


def test_sensitive_mode_never_adds_training_providers():
    chain = allowed_chain(
        "strong", "sensitive", False, "non_personal", allow_training_for_non_personal=True
    )
    assert {p for p, _ in chain} == {"ollama"}


@pytest.mark.parametrize("mode", ["Sensitive", "sensitive ", "", "strict"])
def test_unknown_privacy_mode_raises(mode):
    # Fail closed: a near-miss of "sensitive" must never fall through to the Groq chain.
    with pytest.raises(ValueError, match="privacy_mode"):
        allowed_chain("strong", mode, False, "interview")  # type: ignore[arg-type]


@pytest.mark.parametrize("content", ["Interview", "interview ", "", "personal"])
def test_unknown_content_raises(content):
    with pytest.raises(ValueError, match="content"):
        allowed_chain("strong", "standard", False, content)  # type: ignore[arg-type]


def test_registry_privacy_flags():
    assert not REGISTRY["groq"].trains_on_inputs and not REGISTRY["groq"].zero_retention
    assert not REGISTRY["ollama"].trains_on_inputs and REGISTRY["ollama"].zero_retention
    for name in ("gemini", "mistral", "openrouter"):
        assert REGISTRY[name].trains_on_inputs


@pytest.mark.parametrize("provider", ["groq", "ollama", "gemini", "openrouter"])
def test_second_role_is_a_different_model_family_than_strong(provider):
    spec = REGISTRY[provider]
    assert family(spec.models["second"][0]) != family(spec.models["strong"][0])


def test_every_provider_defines_every_role():
    for spec in REGISTRY.values():
        assert all(spec.models[role] for role in ("strong", "fast", "second"))
