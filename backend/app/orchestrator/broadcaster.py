from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from app.models import DebateEvent


class RoomEventBroadcaster:
    """Zero-idle-overhead in-memory pub/sub for SSE room streams."""

    def __init__(self, max_queue_size: int = 128) -> None:
        self._max_queue_size = max_queue_size
        self._subscribers: dict[str, set[asyncio.Queue[DebateEvent]]] = {}

    @asynccontextmanager
    async def subscribe(self, room_id: str) -> AsyncIterator[asyncio.Queue[DebateEvent]]:
        queue: asyncio.Queue[DebateEvent] = asyncio.Queue(maxsize=self._max_queue_size)
        subs = self._subscribers.setdefault(room_id, set())
        subs.add(queue)
        try:
            yield queue
        finally:
            subs.discard(queue)
            if not subs:
                self._subscribers.pop(room_id, None)

    async def publish(self, event: DebateEvent) -> None:
        subs = self._subscribers.get(event.room_id)
        if not subs:
            return
        for queue in list(subs):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass
