"""REST and Server-Sent Event (SSE) endpoints for live log streaming."""

import asyncio
from collections.abc import AsyncIterator
from http import HTTPStatus
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from ...modules.collection.observability import LogEvent, LogEventBroadcaster

router = APIRouter(prefix="/api/logs", tags=["logs"])


def get_broadcaster(request: Request) -> LogEventBroadcaster:
    """Extract the application-wide log broadcaster instance."""
    return cast(LogEventBroadcaster, request.app.state.log_broadcaster)


BroadcasterDep = Annotated[LogEventBroadcaster, Depends(get_broadcaster)]


@router.get(
    "",
    response_model=list[LogEvent],
    status_code=HTTPStatus.OK,
    summary="Get recent log events",
)
def get_recent_logs(
    broadcaster: BroadcasterDep,
    limit: int = Query(default=100, ge=1, le=500),
    level: str | None = Query(default=None),
    source: str | None = Query(default=None),
) -> list[LogEvent]:
    """Retrieve recent log events with optional level and source filtering."""
    return list(broadcaster.get_history(limit=limit, level=level, source=source))


@router.get(
    "/stream",
    response_class=StreamingResponse,
    summary="Stream live log events via SSE",
)
async def stream_live_logs(
    request: Request,
    broadcaster: BroadcasterDep,
) -> StreamingResponse:
    """Stream real-time crawl and scheduler events using Server-Sent Events."""

    async def event_generator() -> AsyncIterator[str]:
        yield ": connected\n\n"
        try:
            async for event in broadcaster.subscribe_with_heartbeat(
                heartbeat_seconds=2.0
            ):
                if await request.is_disconnected():
                    break
                if event is None:
                    yield ": keepalive\n\n"
                    continue
                yield event.to_sse_data()
        except asyncio.CancelledError:
            return

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
