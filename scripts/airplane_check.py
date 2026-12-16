"""Airplane-mode check (Task 31): the real pipeline, local models only, no network.

With `VERBATIM_OFFLINE=1`, and every outbound socket to a non-loopback address refused, it
runs two Fournil interviews through the real graph:

- `interview_01` from its VTT transcript,
- `interview_03` from its MP3, transcribed on this machine by faster-whisper,

with real Ollama calls, then asserts that:
1. every RunLog row has `provider == "ollama"`,
2. no connection to a non-loopback address was attempted,
3. every stored card quote is found verbatim in its interview's (pseudonymised) turns.

Needs Ollama running with the models in docker-compose.yml, and the faster-whisper model
(`VERBATIM_WHISPER_LOCAL_MODEL`, default "small") and spaCy models already downloaded: the
check itself must not download anything.
"""

import ipaddress
import socket
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fournil_pipeline import PipelineUnavailable, run_fournil

blocked: list[str] = []
_real_connect = socket.socket.connect
_real_create = socket.create_connection


def _is_loopback(host: str) -> bool:
    if host in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _guarded_connect(self: socket.socket, address) -> None:  # type: ignore[no-untyped-def]
    host = address[0] if isinstance(address, tuple) else str(address)
    if self.family in (socket.AF_INET, socket.AF_INET6) and not _is_loopback(str(host)):
        blocked.append(str(host))
        raise ConnectionRefusedError(f"airplane mode: connection to {host} refused")
    _real_connect(self, address)


def _guarded_create(address, *args, **kwargs):  # type: ignore[no-untyped-def]
    if not _is_loopback(str(address[0])):
        blocked.append(str(address[0]))
        raise ConnectionRefusedError(f"airplane mode: connection to {address[0]} refused")
    return _real_create(address, *args, **kwargs)


def main() -> None:
    socket.socket.connect = _guarded_connect  # type: ignore[method-assign]
    socket.create_connection = _guarded_create  # type: ignore[assignment]

    from sqlmodel import Session, select

    from verbatim.db import make_engine
    from verbatim.domain import ParsedTurn, Speaker
    from verbatim.evidence.grounding import ground_quote
    from verbatim.models import EvidenceCard, RunLog, Turn

    with tempfile.TemporaryDirectory() as tmp:
        try:
            run = run_fournil(
                Path(tmp) / "airplane.db",
                offline=True,
                interviews=["interview_01", "interview_03"],
                audio={"interview_03"},
            )
        except PipelineUnavailable as exc:
            raise SystemExit(f"FAIL: {exc}") from None
        assert not run.failed, [(o.name, o.error) for o in run.failed]

        engine = make_engine(run.db_path)
        with Session(engine) as s:
            runs = list(s.exec(select(RunLog)))
            cards = list(s.exec(select(EvidenceCard)))
            ungrounded = []
            for c in cards:
                turns = [
                    ParsedTurn(t.idx, Speaker(t.speaker), None, t.start_s, t.end_s, t.text_pseudo)
                    for t in s.exec(select(Turn).where(Turn.interview_id == c.interview_id))
                ]
                if not ground_quote(c.quote, turns, [t.idx for t in turns]).ok:
                    ungrounded.append(c.quote)
        engine.dispose()

    providers = sorted({r.provider for r in runs})
    assert runs, "No model call was logged"
    assert providers == ["ollama"], f"Non-local providers used: {providers}"
    assert not blocked, f"Non-loopback connections attempted: {sorted(set(blocked))}"
    assert cards, "The models produced no grounded card"
    assert not ungrounded, f"Ungrounded quotes stored: {ungrounded}"
    print(
        f"OK: {len(runs)} model calls, all ollama; {len(cards)} grounded cards; "
        "0 non-loopback connections"
    )


if __name__ == "__main__":
    main()
