"""Automated tests for live log streaming, ring buffer, and SSE endpoint."""

import asyncio
import threading
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.observability import (
    LogEvent,
    LogEventBroadcaster,
)


def _make_event(
    message: str, level: str = "INFO", source: str = "LINKEDIN"
) -> LogEvent:
    return LogEvent(
        timestamp=datetime.now(UTC),
        level=level,
        source=source,
        message=message,
    )


def test_ring_buffer_caps_at_maximum_entries_without_memory_leak() -> None:
    """Ring buffer must strictly cap entries at max_history."""
    broadcaster = LogEventBroadcaster(max_history=5)
    for i in range(10):
        broadcaster.publish(_make_event(f"Event {i}"))

    history = broadcaster.get_history(limit=10)
    assert len(history) == 5
    # Most recent should be Event 9
    assert history[0].message == "Event 9"
    # Oldest in buffer should be Event 5
    assert history[-1].message == "Event 5"


def test_broadcaster_filters_history_by_level_and_source() -> None:
    """Broadcaster can filter history by severity level and originating source."""
    broadcaster = LogEventBroadcaster(max_history=50)
    broadcaster.publish(_make_event("Page 1 fetched", level="INFO", source="LINKEDIN"))
    broadcaster.publish(_make_event("429 rate limit", level="WARNING", source="INDEED"))
    broadcaster.publish(_make_event("Parser failure", level="ERROR", source="NAUKRI"))

    warnings = broadcaster.get_history(level="WARNING")
    assert len(warnings) == 1
    assert warnings[0].message == "429 rate limit"

    naukri_logs = broadcaster.get_history(source="NAUKRI")
    assert len(naukri_logs) == 1
    assert naukri_logs[0].level == "ERROR"


def test_get_logs_endpoint_returns_recent_history() -> None:
    """GET /api/logs returns the recent event history as JSON."""
    broadcaster = LogEventBroadcaster(max_history=10)
    broadcaster.publish(_make_event("System started", level="INFO", source="ENGINE"))

    app = create_app(log_broadcaster=broadcaster)
    client = TestClient(app)

    response = client.get("/api/logs?limit=5")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["message"] == "System started"
    assert data[0]["level"] == "INFO"
    assert data[0]["source"] == "ENGINE"


def test_get_logs_endpoint_filters_by_level_and_source() -> None:
    """GET /api/logs respects level and source query parameters."""
    broadcaster = LogEventBroadcaster(max_history=10)
    broadcaster.publish(_make_event("Info event", level="INFO", source="LINKEDIN"))
    broadcaster.publish(_make_event("Warning event", level="WARNING", source="INDEED"))

    app = create_app(log_broadcaster=broadcaster)
    client = TestClient(app)

    res = client.get("/api/logs?level=WARNING")
    assert res.status_code == 200
    assert len(res.json()) == 1
    assert res.json()[0]["level"] == "WARNING"

    res_src = client.get("/api/logs?source=LINKEDIN")
    assert res_src.status_code == 200
    assert len(res_src.json()) == 1
    assert res_src.json()[0]["source"] == "LINKEDIN"


def test_slow_consumer_queue_overflow_drops_oldest_event() -> None:
    """Slow subscribers do not block publisher; queue drops oldest event gracefully."""
    broadcaster = LogEventBroadcaster(max_history=20)

    async def _test() -> None:
        subscriber_gen = broadcaster.subscribe()

        async def _consume() -> LogEvent:
            return await anext(subscriber_gen)

        consume_task: asyncio.Task[LogEvent] = asyncio.create_task(_consume())
        await asyncio.sleep(0.01)

        # Flood 150 events into a 100-maxsize queue
        for i in range(150):
            broadcaster.publish(_make_event(f"Flood event {i}"))

        first_event = await consume_task
        assert "Flood event" in first_event.message
        await subscriber_gen.aclose()

    asyncio.run(_test())


def test_broadcaster_thread_safe_publish_from_worker_thread() -> None:
    """Worker thread publish calls wake async SSE subscribers safely."""
    broadcaster = LogEventBroadcaster(max_history=20)

    async def _test() -> None:
        subscriber_gen = broadcaster.subscribe()
        consume_task: asyncio.Task[LogEvent] = asyncio.create_task(
            anext(subscriber_gen)
        )
        await asyncio.sleep(0.01)

        def _worker() -> None:
            broadcaster.publish(
                _make_event("Worker crawl completed", source="ORCHESTRATOR")
            )

        thread = threading.Thread(target=_worker)
        thread.start()
        thread.join(timeout=2.0)

        received = await asyncio.wait_for(consume_task, timeout=2.0)
        assert received.message == "Worker crawl completed"
        assert received.source == "ORCHESTRATOR"
        await subscriber_gen.aclose()

    asyncio.run(_test())


def test_subscribe_with_heartbeat_emits_keepalive_and_exits_on_close() -> None:
    """Heartbeat yields None when idle and exits immediately on close_subscribers."""
    broadcaster = LogEventBroadcaster(max_history=10)

    async def _test() -> None:
        stream = broadcaster.subscribe_with_heartbeat(heartbeat_seconds=0.05)
        keepalive = await asyncio.wait_for(anext(stream), timeout=1.0)
        assert keepalive is None

        broadcaster.publish(_make_event("Live log arrived", source="STORAGE"))
        live_item = await asyncio.wait_for(anext(stream), timeout=1.0)
        assert live_item is not None
        assert live_item.message == "Live log arrived"

        broadcaster.close_subscribers()
        remaining = [item async for item in stream]
        assert remaining == []
        assert broadcaster.subscriber_count == 0

    asyncio.run(_test())
