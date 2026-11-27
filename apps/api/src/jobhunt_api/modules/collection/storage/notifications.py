"""SQLite persistence helpers for persistent user notifications."""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .database import get_connection

NOTIFICATION_RETENTION_DAYS = 7
VALID_NOTIFICATION_TYPES: frozenset[str] = frozenset(
    {"crawl", "match", "sync", "system", "warning", "error"}
)


@dataclass(frozen=True, slots=True)
class NotificationInput:
    """Data payload for creating a persistent user notification."""

    title: str
    message: str
    notif_type: str = "system"
    action_route: str | None = None
    dedupe_key: str | None = None
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class NotificationRecord:
    """Persisted notification record returned to API routes."""

    id: str
    title: str
    message: str
    type: str
    timestamp: str
    read: bool
    action_route: str | None = None


def _normalize_type(raw_type: str) -> str:
    lowered = raw_type.strip().lower()
    return lowered if lowered in VALID_NOTIFICATION_TYPES else "system"


def _row_to_record(row: sqlite3.Row) -> NotificationRecord:
    return NotificationRecord(
        id=str(row["id"]),
        title=str(row["title"]),
        message=str(row["message"]),
        type=str(row["type"]),
        timestamp=str(row["created_at"]),
        read=bool(row["is_read"]),
        action_route=(
            str(row["action_route"]) if row["action_route"] is not None else None
        ),
    )


def purge_expired_notifications_in_conn(
    conn: sqlite3.Connection, *, days: int = NOTIFICATION_RETENTION_DAYS
) -> int:
    """Delete notifications older than the retention window in an active conn."""
    modifier = f"-{days} days"
    cursor = conn.execute(
        "DELETE FROM notifications WHERE julianday(created_at) < julianday('now', ?)",
        (modifier,),
    )
    return max(0, int(cursor.rowcount))


def purge_expired_notifications(
    db_path: Path, *, days: int = NOTIFICATION_RETENTION_DAYS
) -> int:
    """Delete notifications older than retention days from SQLite."""
    with get_connection(db_path) as conn:
        purged = purge_expired_notifications_in_conn(conn, days=days)
        conn.commit()
    return purged


def insert_notification(
    db_path: Path, entry: NotificationInput
) -> NotificationRecord | None:
    """Persist one notification; skip duplicates when dedupe_key already exists."""
    notif_id = uuid4().hex
    notif_type = _normalize_type(entry.notif_type)
    created_iso = (entry.created_at or datetime.now(UTC)).isoformat()
    query = """
    INSERT INTO notifications (
        id, dedupe_key, title, message, type, action_route, is_read, created_at
    ) VALUES (?, ?, ?, ?, ?, ?, 0, ?)
    ON CONFLICT(dedupe_key) WHERE dedupe_key IS NOT NULL DO NOTHING;
    """
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            query,
            (
                notif_id,
                entry.dedupe_key,
                entry.title,
                entry.message,
                notif_type,
                entry.action_route,
                created_iso,
            ),
        )
        conn.commit()
        if cursor.rowcount == 0:
            return None
    return NotificationRecord(
        id=notif_id,
        title=entry.title,
        message=entry.message,
        type=notif_type,
        timestamp=created_iso,
        read=False,
        action_route=entry.action_route,
    )


def fetch_notifications(
    db_path: Path,
    *,
    limit: int = 50,
    retention_days: int = NOTIFICATION_RETENTION_DAYS,
) -> tuple[list[NotificationRecord], int]:
    """Auto-purge expired items and return newest notifications plus unread count."""
    with get_connection(db_path) as conn:
        purged = purge_expired_notifications_in_conn(conn, days=retention_days)
        if purged > 0:
            conn.commit()
        rows = conn.execute(
            """
            SELECT id, title, message, type, action_route, is_read, created_at
            FROM notifications
            ORDER BY created_at DESC, rowid DESC
            LIMIT ?;
            """,
            (limit,),
        ).fetchall()
        unread_row = conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE is_read = 0;"
        ).fetchone()
    unread_count = int(unread_row[0]) if unread_row else 0
    return [_row_to_record(row) for row in rows], unread_count


def set_notification_read(db_path: Path, notification_id: str) -> bool:
    """Mark one notification as read; return True if it existed."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "UPDATE notifications SET is_read = 1 WHERE id = ?;",
            (notification_id,),
        )
        conn.commit()
        return cursor.rowcount > 0


def set_all_notifications_read(db_path: Path) -> int:
    """Mark all unread notifications as read; return updated row count."""
    with get_connection(db_path) as conn:
        cursor = conn.execute("UPDATE notifications SET is_read = 1 WHERE is_read = 0;")
        conn.commit()
        return max(0, int(cursor.rowcount))


def remove_notification(db_path: Path, notification_id: str) -> bool:
    """Delete one notification by ID; return True if removed."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM notifications WHERE id = ?;",
            (notification_id,),
        )
        conn.commit()
        return cursor.rowcount > 0


def clear_all_notifications(db_path: Path) -> int:
    """Delete every persisted notification; return deleted row count."""
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM notifications;")
        conn.commit()
        return max(0, int(cursor.rowcount))
