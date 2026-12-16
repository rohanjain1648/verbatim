from verbatim.config import Settings


def test_threshold_defaults_match_spec():
    t = Settings().t
    assert t.level_weights == {5: 5.0, 4: 4.0, 3: 3.0, 2: 1.0, 1: 0.5, 0: 0.0}
    assert (t.min_strong_interviewees, t.support_ratio, t.strong_level) == (3, 2.0, 3)
    assert (t.friends_strong_warning, t.segment_warning, t.small_n) == (0.5, 0.7, 5)
    assert (t.asym_gap, t.asym_min_each, t.friends_supporters) == (0.30, 5, 0.5)


def test_empty_env_values_fall_back_to_defaults(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "VERBATIM_MODE=\n"
        "VERBATIM_GROQ_API_KEY=\n"
        "VERBATIM_OLLAMA_BASE_URL=\n"
        "VERBATIM_PRIVACY_MODE=\n"
        "VERBATIM_GROQ_ZDR_CONFIRMED=\n"
        "VERBATIM_INTERVIEWER_NAME=\n"
    )
    s = Settings(_env_file=env_file)
    assert s.mode == "local"
    assert s.privacy_mode == "standard"
    assert s.groq_zdr_confirmed is False


def test_training_providers_for_non_personal_content_are_off_by_default():
    assert Settings(_env_file=None).allow_training_providers_for_non_personal is False
