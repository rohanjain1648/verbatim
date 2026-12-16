"""Offline flag (`VERBATIM_OFFLINE=1`) blocks remote providers (Task 31)."""

from verbatim.llm.providers import allowed_chain


def test_offline_flag_blocks_remote_providers(monkeypatch):
    monkeypatch.setenv("VERBATIM_OFFLINE", "1")
    for role in ("strong", "fast", "second"):
        for mode in ("standard", "sensitive"):
            for content in ("interview", "non_personal"):
                chain = allowed_chain(role, mode, True, content, allow_training_for_non_personal=True)
                assert chain and all(provider == "ollama" for provider, _ in chain)
