"""Imports every post-process hook module, in the order its hook must run.

Each hook module registers itself when it is imported (`interview_graph.register_post_process_hook`),
so the order of the hooks is the order of the imports. This module is the one place that fixes it,
and `api/main.py` imports it so that a running server has every hook. Append a new hook's module
to `HOOK_MODULES`, after the hooks it must follow.

    1. `hypotheses.service`: `lock_project_hypotheses` (registers itself first, whatever the order)
    2. `coaching.service`: `run_coaching`
    3. `judgment.verdict`: `refresh_new_evidence_badges`
    4. `judgment.tripwires`: `check_tripwires`
"""

from importlib import import_module

from verbatim.coaching.service import run_coaching
from verbatim.hypotheses.service import lock_project_hypotheses
from verbatim.judgment.tripwires import check_tripwires
from verbatim.judgment.verdict import refresh_new_evidence_badges
from verbatim.pipeline import interview_graph

HOOK_MODULES = (
    "verbatim.hypotheses.service",
    "verbatim.coaching.service",
    "verbatim.judgment.verdict",
    "verbatim.judgment.tripwires",
)

for _name in HOOK_MODULES:
    import_module(_name)

for _hook, _first in (
    (lock_project_hypotheses, True),
    (run_coaching, False),
    (refresh_new_evidence_badges, False),
    (check_tripwires, False),
):
    interview_graph.register_post_process_hook(_hook, first=_first)
