"""Build `data/demo_seed.db` by running the 8 Fournil interviews through the real pipeline.

Every card, coaching note, run-log row and cache entry in the seed comes from real model calls
(Groq when `VERBATIM_GROQ_API_KEY` is set, local Ollama otherwise). Nothing is hard-coded, so
the hosted cost meter, the trace popovers and the board show what the models actually did.
Hosted visitors then browse that finished project at zero extra tokens: their sandboxes are
copies of this file, and repeated prompts are answered from its LLM cache.

Usage:
    python scripts/build_demo_seed.py [out.db] [--offline]

The seed is only replaced when all 8 interviews finish; a failed run leaves the old seed alone.
"""

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fournil_pipeline import ROOT, PipelineUnavailable, run_fournil


def build_demo_seed(dst_path: Path = ROOT / "data" / "demo_seed.db", offline: bool = False) -> Path:
    dst_path = Path(dst_path)
    work = dst_path.with_name(dst_path.stem + ".building.db")
    run = run_fournil(work, offline=offline)
    if run.failed:
        work.unlink(missing_ok=True)
        names = ", ".join(f"{o.name} ({o.error})" for o in run.failed)
        raise SystemExit(f"Seed not written: {len(run.failed)} interview(s) failed: {names}")
    shutil.move(str(work), str(dst_path))
    print(f"Wrote {dst_path}")
    return dst_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", nargs="?", default=str(ROOT / "data" / "demo_seed.db"))
    parser.add_argument("--offline", action="store_true", help="local Ollama models only")
    args = parser.parse_args()
    try:
        build_demo_seed(Path(args.out), offline=args.offline)
    except PipelineUnavailable as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
