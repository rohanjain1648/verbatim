"""Publish the hosted backend to a Hugging Face Docker Space.

Usage: python scripts/deploy_space.py [owner/space-name] [--cors-regex REGEX]

Needs `hf auth login` (or HF_TOKEN in the environment or .env) and a real `data/demo_seed.db` built by `make demo-seed`.
The shared Groq key is read from VERBATIM_GROQ_API_KEY (environment or .env) and stored as a
Space secret; it is never printed or written into the uploaded files.
"""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / ".space-build"
DEFAULT_CORS_REGEX = r"https://verbatim[a-z0-9-]*\.vercel\.app"
SKIP = shutil.ignore_patterns(
    "__pycache__", ".pytest_cache", ".ruff_cache", "*.pyc", "tests", "work", "audio"
)


def read_env(var: str) -> str | None:
    """Read `var` from the environment, falling back to the repo's .env file."""
    key = os.environ.get(var)
    env_file = ROOT / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == var:
                key = value.strip().strip("\"'")
    return key or None


def stage() -> None:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir()
    shutil.copy(ROOT / "space" / "README.md", STAGE / "README.md")
    shutil.copy(ROOT / "backend" / "Dockerfile", STAGE / "Dockerfile")
    for name in ("backend", "scripts", "evals"):
        shutil.copytree(ROOT / name, STAGE / name, ignore=SKIP)
    (STAGE / "data").mkdir()
    shutil.copy(ROOT / "data" / "demo_seed.db", STAGE / "data" / "demo_seed.db")
    shutil.copytree(ROOT / "data" / "fournil", STAGE / "data" / "fournil", ignore=SKIP)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("repo_id", nargs="?", default=None)
    parser.add_argument("--cors-regex", default=DEFAULT_CORS_REGEX)
    args = parser.parse_args()

    if not (ROOT / "data" / "demo_seed.db").exists():
        raise SystemExit("data/demo_seed.db is missing: run `make demo-seed` first (needs a model).")

    api = HfApi(token=read_env("HF_TOKEN"))  # None falls back to `hf auth login`
    repo_id = args.repo_id or f"{api.whoami()['name']}/verbatim"
    stage()
    api.create_repo(repo_id, repo_type="space", space_sdk="docker", exist_ok=True)
    api.upload_folder(repo_id=repo_id, repo_type="space", folder_path=STAGE)
    api.add_space_variable(repo_id, "VERBATIM_CORS_ORIGIN_REGEX", args.cors_regex)
    key = read_env("VERBATIM_GROQ_API_KEY")
    if key:
        api.add_space_secret(repo_id, "VERBATIM_GROQ_API_KEY", key)
    else:
        print("No VERBATIM_GROQ_API_KEY found: live runs need a visitor's own Groq key.")
    owner, name = repo_id.split("/")
    print(f"Space: https://huggingface.co/spaces/{repo_id}")
    print(f"API:   https://{owner}-{name}.hf.space".lower().replace("_", "-"))


if __name__ == "__main__":
    main()
