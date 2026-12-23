"""In-process fan-out to WebSocket clients.

Price ticks are public and go to everyone. Messages published with a `user_id`
(price alerts) go only to connections that proved they belong to that user.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field


@dataclass(eq=False)
class Subscriber:
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=200))
    user_id: str | None = None

    def offer(self, data: str) -> None:
        if self.queue.full():  # slow consumer: drop the oldest message
            self.queue.get_nowait()
        self.queue.put_nowait(data)


class Broadcaster:
    def __init__(self) -> None:
        self._subs: set[Subscriber] = set()

    def subscribe(self) -> Subscriber:
        sub = Subscriber(asyncio.get_running_loop())
        self._subs.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self._subs.discard(sub)

    @property
    def clients(self) -> int:
        return len(self._subs)

    def publish(self, message: dict, user_id: str | None = None) -> None:
        """Safe to call from any thread: delivery is handed to the subscriber's event loop."""
        data = json.dumps(message, default=str)
        for sub in list(self._subs):
            if user_id is None or sub.user_id == user_id:
                sub.loop.call_soon_threadsafe(sub.offer, data)


broadcaster = Broadcaster()
