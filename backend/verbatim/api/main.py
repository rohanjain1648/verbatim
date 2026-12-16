from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from verbatim import db
from verbatim.api import (
    routes_actions,
    routes_cards,
    routes_coaching,
    routes_decisions,
    routes_interviews,
    routes_meta,
    routes_projects,
    routes_report,
    routes_rounds,
    sandbox,
    sse,
)
from verbatim.config import get_settings

# Before the route modules: some of them import `verdict` or `tripwires`, so the registry fixes
# the hook order first (`register_post_process_hook` replaces by name, keeping the tail order).
from verbatim.pipeline import hook_registry  # noqa: F401
from verbatim.pipeline.service import fail_interrupted


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Nothing runs before startup, so an interview still "processing" was cut off by a stop.
    fail_interrupted(db.default_engine())
    sandbox.cleanup_sandboxes(get_settings().sandboxes_dir)
    yield


app = FastAPI(title="Verbatim", lifespan=lifespan)
# The frontend runs on another origin (localhost:3000, or Vercel in front of the hosted Space)
# and sends custom headers, so browsers preflight every call: without this, none would pass.
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_origin_regex=get_settings().cors_origin_regex,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Content-Type", "X-Verbatim-Session", "X-Groq-Key"],
    expose_headers=["Content-Disposition"],
)
app.include_router(routes_projects.router)
app.include_router(routes_interviews.router)
app.include_router(routes_coaching.router)
app.include_router(routes_cards.router)
app.include_router(routes_rounds.router)
app.include_router(routes_decisions.router)
app.include_router(routes_actions.router)
app.include_router(routes_report.router)
app.include_router(routes_meta.router)
app.include_router(sandbox.router)
app.include_router(sse.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": get_settings().mode}
