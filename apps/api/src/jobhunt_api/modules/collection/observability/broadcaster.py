"""In-memory bounded ring buffer and real-time SSE broadcaster."""

import asyncio
import contextlib
import threading
from collections import deque
from collections.abc import AsyncGenerator, Sequence

from .models import LogEvent

DEFAULT_RING_BUFFER_SIZE = 500
DEFAULT_SUBSCRIBER_QUEUE_SIZE = 100
DEFAULT_HEARTBEAT_SECONDS = 2.0
_Subscriber = tuple[asyncio.AbstractEventLoop, asyncio.Queue[LogEvent | None]]


def _enqueue_item(queue: asyncio.Queue[LogEvent | None], item: LogEvent | None) -> None:
    """Push item into subscriber queue, evicting oldest entry if full."""
    try:
        queue.put_nowait(item)
    except asyncio.QueueFull:
        try:
            queue.get_nowait()
            queue.put_nowait(item)
        except asyncio.QueueEmpty, asyncio.QueueFull:
            pass


def _dispatch_to_subscribers(
    subscribers: tuple[_Subscriber, ...], item: LogEvent | None
) -> None:
    """Safely enqueue an event or shutdown sentinel across event loops."""
    try:
        active_loop = asyncio.get_running_loop()
    except RuntimeError:
        active_loop = None

    for sub_loop, queue in subscribers:
        if active_loop is sub_loop:
            _enqueue_item(queue, item)
        elif not sub_loop.is_closed():
            with contextlib.suppress(RuntimeError):
                sub_loop.call_soon_threadsafe(_enqueue_item, queue, item)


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
        _dispatch_to_subscribers(subscribers, event)

    def close_subscribers(self) -> None:
        """Signal active subscribers to exit cleanly on server shutdown/reload."""
        with self._lock:
            subscribers = tuple(self._subscribers)
            self._subscribers.clear()
        _dispatch_to_subscribers(subscribers, None)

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
        async for event in self.subscribe_with_heartbeat(heartbeat_seconds=None):
            if event is not None:
                yield event

    async def subscribe_with_heartbeat(
        self, heartbeat_seconds: float | None = DEFAULT_HEARTBEAT_SECONDS
    ) -> AsyncGenerator[LogEvent | None]:
        """Yield live events, or None on heartbeat timeout, exiting on None sentinel."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[LogEvent | None] = asyncio.Queue(
            maxsize=DEFAULT_SUBSCRIBER_QUEUE_SIZE
        )
        entry: _Subscriber = (loop, queue)
        with self._lock:
            self._subscribers.add(entry)
        try:
            while True:
                if heartbeat_seconds is None:
                    item = await queue.get()
                else:
                    try:
                        item = await asyncio.wait_for(
                            queue.get(), timeout=heartbeat_seconds
                        )
                    except TimeoutError:
                        yield None
                        continue
                if item is None:
                    break
                yield item
        finally:
            with self._lock:
                self._subscribers.discard(entry)

    def clear(self) -> None:
        """Clear the in-memory ring buffer."""
        with self._lock:
            self._history.clear()
