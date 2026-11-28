"""SQLite persistence helpers for global scraper failure (Code Red) alerts."""

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .database import get_connection


@dataclass(frozen=True)
class CodeRedStatus:
    """Persistent state of the global Code Red scraper failure alarm."""

    active: bool = False
    sources: tuple[str, ...] = ()
    title: str = ""
    message: str = ""
    triggered_at: str | None = None
    acknowledged_at: str | None = None


def _parse_sources(raw_json: object) -> tuple[str, ...]:
    if not isinstance(raw_json, str):
        return ()
    try:
        parsed = json.loads(raw_json)
    except ValueError:
        return ()
    if not isinstance(parsed, list):
        return ()
    cleaned = [str(item).strip().lower() for item in parsed if str(item).strip()]
    return tuple(dict.fromkeys(cleaned))


def _row_to_status(row: sqlite3.Row | None) -> CodeRedStatus:
    if row is None:
        return CodeRedStatus()
    return CodeRedStatus(
        active=bool(row["active"]),
        sources=_parse_sources(row["sources_json"]),
        title=str(row["title"] or ""),
        message=str(row["message"] or ""),
        triggered_at=str(row["triggered_at"]) if row["triggered_at"] else None,
        acknowledged_at=(
            str(row["acknowledged_at"]) if row["acknowledged_at"] else None
        ),
    )


def fetch_code_red_status(db_path: Path | str) -> CodeRedStatus:
    """Return the current Code Red scraper alert state from SQLite."""
    query = (
        "SELECT active, sources_json, title, message, triggered_at, acknowledged_at "
        "FROM scraper_alert_state WHERE id = 1;"
    )
    with get_connection(db_path) as conn:
        row = conn.execute(query).fetchone()
    return _row_to_status(row)


def activate_code_red_state(
    db_path: Path | str,
    *,
    title: str,
    message: str,
    sources: tuple[str, ...] = (),
) -> CodeRedStatus:
    """Latch Code Red alert on scraper failure, merging affected board names."""
    now_iso = datetime.now(UTC).isoformat()
    cleaned_new = tuple(s.strip().lower() for s in sources if s.strip())
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT active, sources_json, triggered_at "
            "FROM scraper_alert_state WHERE id = 1;"
        ).fetchone()
        existing_sources = (
            _parse_sources(row["sources_json"]) if row and row["active"] else ()
        )
        merged_sources = tuple(dict.fromkeys((*existing_sources, *cleaned_new)))
        triggered_at = (
            str(row["triggered_at"])
            if row and row["active"] and row["triggered_at"]
            else now_iso
        )
        conn.execute(
            """
            INSERT INTO scraper_alert_state (
                id, active, sources_json, title, message, triggered_at, acknowledged_at
            )
            VALUES (1, 1, ?, ?, ?, ?, NULL)
            ON CONFLICT(id) DO UPDATE SET
                active = 1,
                sources_json = excluded.sources_json,
                title = excluded.title,
                message = excluded.message,
                triggered_at = excluded.triggered_at,
                acknowledged_at = NULL;
            """,
            (json.dumps(list(merged_sources)), title, message, triggered_at),
        )
        conn.commit()
    return CodeRedStatus(
        active=True,
        sources=merged_sources,
        title=title,
        message=message,
        triggered_at=triggered_at,
        acknowledged_at=None,
    )


def clear_code_red_state(db_path: Path | str) -> CodeRedStatus:
    """Acknowledge and silence the active Code Red alarm in SQLite."""
    now_iso = datetime.now(UTC).isoformat()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO scraper_alert_state (
                id, active, sources_json, title, message, triggered_at, acknowledged_at
            )
            VALUES (1, 0, '[]', '', '', NULL, ?)
            ON CONFLICT(id) DO UPDATE SET
                active = 0,
                sources_json = '[]',
                title = '',
                message = '',
                triggered_at = NULL,
                acknowledged_at = excluded.acknowledged_at;
            """,
            (now_iso,),
        )
        conn.commit()
    return CodeRedStatus(active=False, acknowledged_at=now_iso)
