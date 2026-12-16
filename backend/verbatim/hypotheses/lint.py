"""Hypothesis lint (spec 4 step 2): wording suggestions from a fast model, never applied.

The lint only reads a hypothesis and returns advice; saving a change is the founder's own edit.
The prompt gets the hypothesis's code, type, statement, threshold and falsification text from an
explicit list, and nothing else: the founder's prior confidence stays out of it.
"""

from verbatim.llm.client import LlmClient
from verbatim.llm.schemas import HypothesisLintOut
from verbatim.models import Hypothesis

# The only kinds the app shows; a suggestion of any other kind is dropped.
KINDS = ("not_falsifiable", "two_claims", "vague_segment", "solution_in_problem")


def _one_line(text: str) -> str:
    """Whitespace collapsed, so a statement can never start a second prompt line."""
    return " ".join(text.split())


def hypothesis_line(hypothesis: Hypothesis) -> str:
    """The hypothesis in the prompt's line format: `H1 [type] statement | threshold | falsify`."""
    falsify = _one_line(hypothesis.falsify_text) or "(none)"
    return (
        f"{hypothesis.code} [{hypothesis.type}] {_one_line(hypothesis.statement)}"
        f" | threshold: k={hypothesis.k_threshold} | falsify: {falsify}"
    )


def lint_hypothesis(
    client: LlmClient, hypothesis: Hypothesis, privacy_mode: str
) -> list[dict[str, str]]:
    """Suggestions `[{kind, text}]` for one hypothesis, in the model's order.

    A suggestion of a kind outside `KINDS`, or without text, is dropped. The text is not
    interview content, so a fast model on any allowed provider may answer.
    """
    out = client.complete_json(
        "fast",
        "hypothesis_lint",
        {"hypothesis": hypothesis_line(hypothesis)},
        HypothesisLintOut,
        content="non_personal",
        step="hypothesis_lint",
        privacy_mode=privacy_mode,
    )
    assert isinstance(out, HypothesisLintOut)
    return [
        {"kind": item.kind, "text": item.text.strip()}
        for item in out.suggestions
        if item.kind in KINDS and item.text.strip()
    ]
