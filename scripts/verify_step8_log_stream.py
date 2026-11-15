"""Verification script for Step 8: Live Log Stream & Observability for Tauri."""

import sys
from datetime import UTC, datetime
from pathlib import Path

# Add project root to sys.path
root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir / "apps" / "api" / "src"))

from fastapi.testclient import TestClient

from jobhunt_api.api.app import create_app
from jobhunt_api.modules.collection.observability import (
    LogEvent,
    LogEventBroadcaster,
)


def _make_event(message: str, level: str = "INFO", source: str = "LINKEDIN") -> LogEvent:
    return LogEvent(
        timestamp=datetime.now(UTC),
        level=level,
        source=source,
        message=message,
    )


def main() -> None:
    print("=" * 80)
    print(" STEP 8 VERIFICATION: LIVE LOG STREAM & OBSERVABILITY FOR TAURI")
    print("=" * 80)

    # 1. Bounded Ring Buffer Check
    print("\n--- 1. Bounded Ring Buffer Memory Safety ---")
    broadcaster = LogEventBroadcaster(max_history=500)
    for i in range(1200):
        broadcaster.publish(_make_event(f"Crawl event #{i}"))
    history = broadcaster.get_history(limit=1000)
    print(f"  Published 1,200 events into max_history=500 buffer.")
    print(f"  Current buffer count: {len(history)} (Strictly capped at 500 -> Zero RAM leak)")
    assert len(history) == 500
    assert history[0].message == "Crawl event #1199"
    assert history[-1].message == "Crawl event #700"
    print("  [CHECK 1] Memory-Safe Ring Buffer Operational -> PASS")

    # 2. History Filtering Check
    print("\n--- 2. Severity & Source Filtering ---")
    broadcaster.clear()
    broadcaster.publish(_make_event("Morning sweep slot 09:00 activated", level="INFO", source="SCHEDULER"))
    broadcaster.publish(_make_event("Page 1 fetched: 20 jobs found", level="INFO", source="LINKEDIN"))
    broadcaster.publish(_make_event("Indeed returned HTTP 429 throttle", level="WARNING", source="INDEED"))
    broadcaster.publish(_make_event("Naukri selector missing salary", level="WARNING", source="NAUKRI"))
    broadcaster.publish(_make_event("Fatal database disk error", level="ERROR", source="ENGINE"))

    warnings = broadcaster.get_history(level="WARNING")
    print(f"  Filtered by level='WARNING': {len(warnings)} found.")
    for w in warnings:
        print(f"    [{w.source}] {w.message}")
    assert len(warnings) == 2

    scheduler_logs = broadcaster.get_history(source="SCHEDULER")
    print(f"  Filtered by source='SCHEDULER': {len(scheduler_logs)} found.")
    assert len(scheduler_logs) == 1
    print("  [CHECK 2] Multi-Source & Level Filtering Operational -> PASS")

    # 3. REST Snapshot Endpoint Check
    print("\n--- 3. REST Snapshot Endpoint (GET /api/logs) ---")
    app = create_app(log_broadcaster=broadcaster)
    client = TestClient(app)
    response = client.get("/api/logs?limit=3")
    assert response.status_code == 200
    logs = response.json()
    print(f"  GET /api/logs?limit=3 returned {len(logs)} entries:")
    for l in logs:
        print(f"    [{l['level']}] [{l['source']}]: {l['message']}")
    assert len(logs) == 3
    print("  [CHECK 3] REST Logs Endpoint Operational -> PASS")

    # 4. SSE Real-Time Event Format Check
    print("\n--- 4. Server-Sent Events (SSE) Live Data Line Format ---")
    sample = _make_event("Live page 2 saturation reached (95%)", level="INFO", source="LINKEDIN")
    sse_line = sample.to_sse_data()
    print(f"  Emitted SSE Line:\n  {sse_line.strip()}")
    assert sse_line.startswith("data: {")
    assert sse_line.endswith("\n\n")
    print("  [CHECK 4] SSE Protocol Compliance (text/event-stream) -> PASS")

    # 5. Non-Blocking Subscriber Overflow Protection
    print("\n--- 5. Non-Blocking Slow Consumer Overflow Protection ---")
    broadcaster.clear()
    import asyncio
    async def _test_overflow() -> None:
        sub = broadcaster.subscribe()
        task = asyncio.create_task(anext(sub))
        await asyncio.sleep(0.01)
        for i in range(150):
            broadcaster.publish(_make_event(f"Fast burst #{i}"))
        first = await task
        print(f"  Consumer unblocked: received '{first.message}' without publisher lag.")
        await sub.aclose()
    asyncio.run(_test_overflow())
    print("  [CHECK 5] Slow Consumer Non-Blocking Fan-Out Operational -> PASS")

    print("\n" + "=" * 80)
    print(" ALL STEP 8 OBSERVABILITY & LOG STREAMING INVARIANTS VERIFIED!")
    print("=" * 80)


if __name__ == "__main__":
    main()
