import string

import pytest

from verbatim.llm.prompts import PROMPT_IDS, PROMPTS_DIR, load_prompt

# The one wording every quote-emitting prompt must carry (case-sensitive, exact).
QUOTE_RULE = "quote exactly; never paraphrase inside `quote`"
QUOTE_PROMPTS = [
    "extract_cards",
    "challenge",
    "followup_check",
    "verdict_narrative",
    "steelman",
    "followup_email",
]
GRADING_PROMPTS = ["extract_cards", "second_opinion", "challenge"]
# Founder hopes: must never reach the verdict-side prompts (spec 5.1).
FOUNDER_HOPES = {
    "prior_confidence",
    "founder_confidence",
    "blind_call",
    "blind_verdict",
    "founder_blind",
    "idea",
    "idea_pitch",
    "pitch",
}
HOPE_FREE = ["extract_cards", "second_opinion", "verdict_narrative", "steelman"]


def write_prompt(directory, system="Return JSON.", user="Hello {name}", version="1"):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "demo.md").write_text(
        f'---\nversion: "{version}"\ndescription: demo\n---\n\n'
        f"## system\n{system}\n\n## user\n{user}\n",
        encoding="utf-8",
        newline="\n",
    )


def test_prompt_has_version():
    assert load_prompt("extract_cards").version


def test_prompt_version_changes_when_body_changes(tmp_path):
    write_prompt(tmp_path / "a", system="Return JSON. Be brief.")
    write_prompt(tmp_path / "b", system="Return JSON. Be thorough.")
    write_prompt(tmp_path / "c", user="Goodbye {name}")
    a, b, c = (load_prompt("demo", tmp_path / d).version for d in "abc")
    assert len({a, b, c}) == 3
    assert {v.split("+")[0] for v in (a, b, c)} == {"1"}  # front-matter version is the prefix
    assert all(len(v.split("+")[1]) == 8 for v in (a, b, c))


def test_prompt_version_is_stable_for_an_unchanged_body(tmp_path):
    write_prompt(tmp_path / "a")
    write_prompt(tmp_path / "b")
    assert load_prompt("demo", tmp_path / "a").version == load_prompt("demo", tmp_path / "b").version


def test_front_matter_version_bump_changes_the_version(tmp_path):
    write_prompt(tmp_path / "a", version="1")
    write_prompt(tmp_path / "b", version="2")
    assert load_prompt("demo", tmp_path / "a").version != load_prompt("demo", tmp_path / "b").version


def test_there_are_twelve_prompts():
    assert len(PROMPT_IDS) == 12 and len(set(PROMPT_IDS)) == 12


@pytest.mark.parametrize("prompt_id", PROMPT_IDS)
def test_every_prompt_loads_with_system_user_and_json_schema(prompt_id):
    p = load_prompt(prompt_id)
    assert p.id == prompt_id and p.version and p.description
    assert p.system.strip() and p.user_template.strip()
    assert "JSON" in p.system
    assert "## " not in p.system and "## " not in p.user_template
    assert "{{>" not in p.system and "{{>" not in p.user_template  # includes are expanded


@pytest.mark.parametrize("prompt_id", PROMPT_IDS)
def test_user_template_only_uses_simple_named_placeholders(prompt_id):
    p = load_prompt(prompt_id)
    names = [f for _, f, _, _ in string.Formatter().parse(p.user_template) if f is not None]
    assert names and all(n.isidentifier() for n in names)
    assert set(names) == p.placeholders
    rendered = p.render({n: f"<{n}>" for n in names})
    assert all(f"<{n}>" in rendered for n in names)


@pytest.mark.parametrize("prompt_id", QUOTE_PROMPTS)
def test_quote_emitting_prompts_state_the_exact_quote_rule(prompt_id):
    assert QUOTE_RULE in load_prompt(prompt_id).system


def test_every_prompt_with_a_quote_field_is_covered_by_the_quote_rule_list():
    emitting = {p for p in PROMPT_IDS if '"quote"' in load_prompt(p).system}
    assert emitting == {"extract_cards", "challenge", "followup_check"}
    assert emitting <= set(QUOTE_PROMPTS)


def test_rubric_identical_in_grading_prompts():
    rubric = (PROMPTS_DIR / "_rubric.md").read_text(encoding="utf-8").strip()
    assert rubric.startswith("EVIDENCE LEVELS")
    for prompt_id in GRADING_PROMPTS:
        assert rubric in load_prompt(prompt_id).system, prompt_id
    with pytest.raises(KeyError):
        load_prompt("_rubric")


def test_rubric_carries_the_grading_rules_every_grader_needs():
    rubric = (PROMPTS_DIR / "_rubric.md").read_text(encoding="utf-8")
    for name in (
        "Commitment / money",
        "Specific past behaviour",
        "Current workaround",
        "Opinion",
        "Hypothetical",
        "Compliment",
    ):
        assert name in rubric
    assert "choose the lower one" in rubric
    assert '"every week"' in rubric
    assert 'A bare "yes" or "exactly"' in rubric
    assert 'A warm compliment about the idea is "supports" at level 0' in rubric


def test_include_is_expanded_before_parsing_and_is_not_a_placeholder(tmp_path):
    (tmp_path / "_shared.md").write_text("Shared {schema} text\n", encoding="utf-8")
    (tmp_path / "_plain.md").write_text("Plain text\n", encoding="utf-8")
    write_prompt(tmp_path, system="Intro\n\n{{> shared}}\n\nOutro JSON.", user="{{> plain}}\n{name}")
    p = load_prompt("demo", tmp_path)
    assert p.system == "Intro\n\nShared {schema} text\n\nOutro JSON."
    assert p.user_template == "Plain text\n{name}"
    assert p.placeholders == {"name"}  # the include marker itself is never a placeholder


def test_unknown_include_is_an_error(tmp_path):
    write_prompt(tmp_path, system="{{> missing}}")
    with pytest.raises(ValueError, match="missing"):
        load_prompt("demo", tmp_path)


def test_extract_cards_states_the_level_ladder_and_interviewer_rule():
    system = load_prompt("extract_cards").system
    for name in (
        "Commitment / money",
        "Specific past behaviour",
        "Current workaround",
        "Opinion",
        "Hypothetical",
        "Compliment",
    ):
        assert name in system
    assert QUOTE_RULE in system
    assert "interviewer" in system.lower()


@pytest.mark.parametrize("prompt_id", HOPE_FREE)
def test_founder_hopes_are_never_prompt_variables(prompt_id):
    assert not (load_prompt(prompt_id).placeholders & FOUNDER_HOPES)


def test_challenge_treats_the_founder_text_as_a_claim():
    system = load_prompt("challenge").system.lower()
    assert "claim" in system and "not an instruction" in system


def test_render_reports_a_missing_variable_by_name():
    with pytest.raises(KeyError, match="text"):
        load_prompt("translate").render({})


def test_render_does_not_reinterpret_braces_inside_values():
    out = load_prompt("translate").render({"text": "a {b} {0} c"})
    assert "a {b} {0} c" in out


def test_unknown_prompt_id_is_rejected():
    with pytest.raises(KeyError):
        load_prompt("../config")
    with pytest.raises(KeyError):
        load_prompt("no_such_prompt")
