"""The post-process hooks are registered in a fixed order (Task 14): `pipeline/hook_registry.py`.

Each check runs in a fresh interpreter: the registration order is made at import time, and the
rest of the suite imports and reloads these modules in whatever order its tests need.
"""

import subprocess
import sys

NAMES = (
    "from verbatim.pipeline import interview_graph; "
    "print(*[hook.__name__ for hook in interview_graph.POST_PROCESS_HOOKS])"
)
IN_ORDER = [
    "lock_project_hypotheses",
    "run_coaching",
    "refresh_new_evidence_badges",
    "check_tripwires",
]


def hooks_after(imports: str) -> list[str]:
    """The names of the post-process hooks in a new interpreter that runs `imports` first."""
    done = subprocess.run(
        [sys.executable, "-c", f"{imports}; {NAMES}"],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    return done.stdout.split()


def test_the_registry_registers_the_hooks_in_their_run_order():
    assert hooks_after("import verbatim.pipeline.hook_registry") == IN_ORDER


def test_importing_the_app_registers_every_hook_in_order():
    # A running server imports `api.main`, which imports the registry: the badge hook is there.
    assert hooks_after("import verbatim.api.main") == IN_ORDER


def test_importing_one_hook_module_registers_only_its_own_hook():
    assert hooks_after("import verbatim.judgment.verdict") == ["refresh_new_evidence_badges"]
