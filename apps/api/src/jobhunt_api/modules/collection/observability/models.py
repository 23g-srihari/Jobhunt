"""Data contracts for live observability and crawl log events."""

from datetime import UTC, datetime
from typing import Annotated

from pydantic import Field

from ..contracts.base import CollectionContract

LogLevel = Annotated[str, Field(pattern=r"^(INFO|WARNING|ERROR|DEBUG)$")]


class LogEvent(CollectionContract):
    """Single observability event emitted during collection or scheduling."""

    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    level: LogLevel = Field(default="INFO")
    source: str = Field(description="Originating module, platform, or service")
    message: str = Field(description="Human-readable event description")

    def to_sse_data(self) -> str:
        """Format event as Server-Sent Event data line."""
        import json

        payload = {
            "timestamp": self.timestamp.isoformat(),
            "level": self.level,
            "source": self.source,
            "message": self.message,
        }
        return f"data: {json.dumps(payload)}\n\n"
