"""In-memory bounded ring buffer and real-time SSE broadcaster."""

import asyncio
from collections import deque
from collections.abc import AsyncGenerator, Sequence

from .models import LogEvent

DEFAULT_RING_BUFFER_SIZE = 500
DEFAULT_SUBSCRIBER_QUEUE_SIZE = 100


class LogEventBroadcaster:
    """Bounded in-memory event store with real-time subscriber fan-out."""

    def __init__(self, max_history: int = DEFAULT_RING_BUFFER_SIZE) -> None:
        self._history: deque[LogEvent] = deque(maxlen=max_history)
        self._subscribers: set[asyncio.Queue[LogEvent]] = set()

    @property
    def subscriber_count(self) -> int:
        """Return the number of actively connected streaming clients."""
        return len(self._subscribers)

    def publish(self, event: LogEvent) -> None:
        """Record an event into the ring buffer and dispatch to subscribers."""
        self._history.append(event)
        for queue in tuple(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                    queue.put_nowait(event)
                except asyncio.QueueEmpty, asyncio.QueueFull:
                    pass

    def get_history(
        self,
        *,
        limit: int = 100,
        level: str | None = None,
        source: str | None = None,
    ) -> Sequence[LogEvent]:
        """Return a filtered snapshot of recent logs in reverse order."""
        filtered = [
            event
            for event in reversed(self._history)
            if (level is None or event.level.upper() == level.upper())
            and (source is None or event.source.upper() == source.upper())
        ]
        return filtered[:limit]

    async def subscribe(self) -> AsyncGenerator[LogEvent, None]:
        """Register a new streaming subscriber and yield live events."""
        queue: asyncio.Queue[LogEvent] = asyncio.Queue(
            maxsize=DEFAULT_SUBSCRIBER_QUEUE_SIZE
        )
        self._subscribers.add(queue)
        try:
            while True:
                event = await queue.get()
                yield event
        finally:
            self._subscribers.discard(queue)

    def clear(self) -> None:
        """Clear the in-memory ring buffer."""
        self._history.clear()
