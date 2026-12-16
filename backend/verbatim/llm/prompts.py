"""Versioned prompt files: `prompts/<id>.md` with YAML front-matter and two body sections.

File layout::

    ---
    version: "1"
    description: one line
    ---

    ## system
    ...instructions and the JSON output schema (never str.format-ed)...

    ## user
    ...template with {variable} placeholders (str.format)...

A line `{{> name}}` inside a file is replaced by the contents of `_name.md` in the same
folder before the file is parsed (shared fragments such as the evidence rubric). Fragments
start with `_`, so they can never be loaded as prompts.

`Prompt.version` is the front-matter version plus a short hash of the final system and user
text (for example `"1+3fa9c2e1"`). Every wording change therefore changes the version, which
is part of every cache key and of every run-log entry, so a stale cached answer cannot
survive a prompt edit. Bump the front-matter version for deliberate, human-visible revisions.
"""

import hashlib
import re
import string
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import yaml

PROMPTS_DIR = Path(__file__).parent / "prompts"

PROMPT_IDS: tuple[str, ...] = (
    "extract_cards",
    "speaker_label",
    "classify_questions",
    "followup_check",
    "second_opinion",
    "verdict_narrative",
    "steelman",
    "challenge",
    "next_interview",
    "followup_email",
    "hypothesis_lint",
    "translate",
)

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.DOTALL)
_SECTION = re.compile(r"^## (system|user)[ \t]*$", re.MULTILINE)
_INCLUDE = re.compile(r"^\{\{> *([a-z][a-z_]*) *\}\}[ \t]*$", re.MULTILINE)


@dataclass(frozen=True)
class Prompt:
    id: str
    version: str
    system: str
    user_template: str
    description: str = ""

    @property
    def placeholders(self) -> set[str]:
        """Names of the `{variable}` fields the user template needs."""
        return {name for _, name, _, _ in string.Formatter().parse(self.user_template) if name}

    def render(self, variables: Mapping[str, Any]) -> str:
        """Fill the user template. Values are inserted as-is (never re-parsed as templates)."""
        missing = self.placeholders - variables.keys()
        if missing:
            raise KeyError(f"prompt {self.id!r} is missing variables: {sorted(missing)}")
        return self.user_template.format_map(dict(variables))


def load_prompt(prompt_id: str, prompts_dir: Path | None = None) -> Prompt:
    """Load a prompt by id from `prompts_dir` (default: the packaged prompts folder)."""
    return _load(prompt_id, Path(prompts_dir) if prompts_dir else PROMPTS_DIR)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _expand_includes(text: str, prompts_dir: Path) -> str:
    def fragment(match: re.Match[str]) -> str:
        path = prompts_dir / f"_{match.group(1)}.md"
        if not path.is_file():
            raise ValueError(f"unknown prompt include: {match.group(1)!r}")
        return _read(path).strip()

    return _INCLUDE.sub(fragment, text)


@cache
def _load(prompt_id: str, prompts_dir: Path) -> Prompt:
    path = prompts_dir / f"{prompt_id}.md"
    if not re.fullmatch(r"[a-z][a-z_]*", prompt_id) or not path.is_file():
        raise KeyError(f"unknown prompt id: {prompt_id!r}")
    text = _expand_includes(_read(path), prompts_dir)  # before anything else parses the text
    front = _FRONT_MATTER.match(text)
    if front is None:
        raise ValueError(f"prompt {prompt_id!r} has no YAML front-matter")
    meta = yaml.safe_load(front.group(1)) or {}
    if not meta.get("version"):
        raise ValueError(f"prompt {prompt_id!r} has no version")
    parts = _SECTION.split(front.group(2))
    # split() with a capture group: [preamble, "system", body, "user", body]
    sections = dict(zip(parts[1::2], parts[2::2], strict=True))
    if set(sections) != {"system", "user"} or parts[0].strip():
        raise ValueError(f"prompt {prompt_id!r} needs exactly '## system' then '## user'")
    system = sections["system"].strip()
    user_template = sections["user"].strip()
    digest = hashlib.sha256(f"{system}\n\0\n{user_template}".encode()).hexdigest()[:8]
    return Prompt(
        id=prompt_id,
        version=f"{meta['version']}+{digest}",
        system=system,
        user_template=user_template,
        description=str(meta.get("description", "")),
    )
