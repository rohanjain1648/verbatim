"""Progress events over server-sent events (spec 7.5).

The pipeline runs in worker threads and publishes `{interview_id, step, status, detail?}` events
for its project. Each open `/api/projects/{pid}/events` stream owns an `asyncio.Queue`; the
broker keeps them in a dict by project and hands every event to each of the project's queues
on the queue's own event loop, so any thread may publish. Events nobody listens to are dropped:
the database, not the stream, is the record of an interview's status.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from threading import Lock
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session
from sse_starlette.sse import EventSourceResponse

from verbatim.db import get_session
from verbatim.models import Project

QUEUE_SIZE = 1000  # per stream; a stalled client loses events rather than growing memory

_Subscriber = tuple[asyncio.AbstractEventLoop, asyncio.Queue]


def _offer(queue: asyncio.Queue, event: dict[str, Any]) -> None:
    try:
        queue.put_nowait(event)
    except asyncio.QueueFull:
        pass


class EventBroker:
    """In-process fan-out of progress events, keyed by project id."""

    def __init__(self) -> None:
        self._subscribers: dict[int, list[_Subscriber]] = {}
        self._lock = Lock()

    def subscribe(self, project_id: int) -> asyncio.Queue:
        """A new queue for this project's events. Call it from the stream's event loop."""
        queue: asyncio.Queue = asyncio.Queue(maxsize=QUEUE_SIZE)
        with self._lock:
            self._subscribers.setdefault(project_id, []).append((asyncio.get_running_loop(), queue))
        return queue

    def unsubscribe(self, project_id: int, queue: asyncio.Queue) -> None:
        with self._lock:
            subscribers = [s for s in self._subscribers.get(project_id, []) if s[1] is not queue]
            if subscribers:
                self._subscribers[project_id] = subscribers
            else:
                self._subscribers.pop(project_id, None)

    def subscriber_count(self, project_id: int) -> int:
        with self._lock:
            return len(self._subscribers.get(project_id, []))

    def publish(self, project_id: int, event: dict[str, Any]) -> None:
        """Hand `event` to every stream of the project. Safe to call from any thread."""
        with self._lock:
            subscribers = list(self._subscribers.get(project_id, []))
        for loop, queue in subscribers:
            try:
                loop.call_soon_threadsafe(_offer, queue, event)
            except RuntimeError:  # the stream's loop is closed: it is gone
                self.unsubscribe(project_id, queue)


broker = EventBroker()


async def progress_stream(events: EventBroker, project_id: int) -> AsyncIterator[dict[str, str]]:
    """SSE messages for one client: each progress event as JSON, until the client leaves."""
    queue = events.subscribe(project_id)
    try:
        while True:
            event = await queue.get()
            yield {"event": "progress", "data": json.dumps(event)}
    finally:
        events.unsubscribe(project_id, queue)


router = APIRouter()


@router.get("/api/projects/{project_id}/events")
def project_events(
    project_id: int, session: Annotated[Session, Depends(get_session)]
) -> EventSourceResponse:
    if session.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found")
    return EventSourceResponse(progress_stream(broker, project_id))
