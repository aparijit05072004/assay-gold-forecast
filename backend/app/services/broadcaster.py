"""In-process pub/sub fan-out to WebSocket clients.

With Redis configured, the ticker also publishes to the `assay:ticks` channel so
additional API workers can subscribe (see README > Scaling out).
"""
from __future__ import annotations

import asyncio
import json
import logging

log = logging.getLogger("assay.broadcast")


class Broadcaster:
    def __init__(self) -> None:
        self._subs: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    @property
    def clients(self) -> int:
        return len(self._subs)

    def publish(self, message: dict) -> None:
        data = json.dumps(message, default=str)
        for q in list(self._subs):
            try:
                q.put_nowait(data)
            except asyncio.QueueFull:  # slow consumer: drop oldest
                try:
                    q.get_nowait()
                    q.put_nowait(data)
                except Exception:  # noqa: BLE001
                    pass


broadcaster = Broadcaster()
