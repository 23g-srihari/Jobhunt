"""In-memory bounded ring buffer and real-time SSE broadcaster."""

import asyncio
import contextlib
import threading
from collections import deque
from collections.abc import AsyncGenerator, Sequence

from .models import LogEvent

DEFAULT_RING_BUFFER_SIZE = 500
DEFAULT_SUBSCRIBER_QUEUE_SIZE = 100
_Subscriber = tuple[asyncio.AbstractEventLoop, asyncio.Queue[LogEvent]]


def _enqueue_event(queue: asyncio.Queue[LogEvent], event: LogEvent) -> None:
    """Push event into subscriber queue, evicting oldest entry if full."""
    try:
        queue.put_nowait(event)
    except asyncio.QueueFull:
        try:
            queue.get_nowait()
            queue.put_nowait(event)
        except asyncio.QueueEmpty, asyncio.QueueFull:
            pass


class LogEventBroadcaster:
    """Bounded in-memory event store with real-time subscriber fan-out."""

    def __init__(self, max_history: int = DEFAULT_RING_BUFFER_SIZE) -> None:
        self._history: deque[LogEvent] = deque(maxlen=max_history)
        self._subscribers: set[_Subscriber] = set()
        self._lock = threading.Lock()

    @property
    def subscriber_count(self) -> int:
        """Return the number of actively connected streaming clients."""
        with self._lock:
            return len(self._subscribers)

    def publish(self, event: LogEvent) -> None:
        """Record an event into the ring buffer and dispatch to subscribers."""
        with self._lock:
            self._history.append(event)
            subscribers = tuple(self._subscribers)

        try:
            active_loop = asyncio.get_running_loop()
        except RuntimeError:
            active_loop = None

        for sub_loop, queue in subscribers:
            if active_loop is sub_loop:
                _enqueue_event(queue, event)
            elif not sub_loop.is_closed():
                with contextlib.suppress(RuntimeError):
                    sub_loop.call_soon_threadsafe(_enqueue_event, queue, event)

    def get_history(
        self,
        *,
        limit: int = 100,
        level: str | None = None,
        source: str | None = None,
    ) -> Sequence[LogEvent]:
        """Return a filtered snapshot of recent logs in reverse order."""
        with self._lock:
            snapshot = tuple(reversed(self._history))
        filtered = [
            event
            for event in snapshot
            if (level is None or event.level.upper() == level.upper())
            and (source is None or event.source.upper() == source.upper())
        ]
        return filtered[:limit]

    async def subscribe(self) -> AsyncGenerator[LogEvent]:
        """Register a new streaming subscriber and yield live events."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[LogEvent] = asyncio.Queue(
            maxsize=DEFAULT_SUBSCRIBER_QUEUE_SIZE
        )
        entry: _Subscriber = (loop, queue)
        with self._lock:
            self._subscribers.add(entry)
        try:
            while True:
                event = await queue.get()
                yield event
        finally:
            with self._lock:
                self._subscribers.discard(entry)

    def clear(self) -> None:
        """Clear the in-memory ring buffer."""
        with self._lock:
            self._history.clear()
