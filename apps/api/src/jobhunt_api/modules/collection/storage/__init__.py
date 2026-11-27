"""SQLite storage repository, database connections, and schema management."""

from .approved_jobs import VALID_PIPELINE_STAGES, ApprovedJobFilter, ApprovedJobRecord
from .database import get_connection, init_database
from .notifications import (
    NOTIFICATION_RETENTION_DAYS,
    NotificationInput,
    NotificationRecord,
)
from .repository import JobHuntRepository

__all__ = [
    "NOTIFICATION_RETENTION_DAYS",
    "VALID_PIPELINE_STAGES",
    "ApprovedJobFilter",
    "ApprovedJobRecord",
    "JobHuntRepository",
    "NotificationInput",
    "NotificationRecord",
    "get_connection",
    "init_database",
]
