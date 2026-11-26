"""SQLite aggregation queries for hunt sessions and local-time activity logs."""

import json
import sqlite3
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path

from .database import get_connection

_BOARD_LABELS: tuple[tuple[str, str], ...] = (
    ("linkedin", "LinkedIn"),
    ("indeed", "Indeed"),
    ("naukri", "Naukri"),
)
_HUNT_SOURCES = (
    "('ORCHESTRATOR', 'SCHEDULER', 'COLLECTOR', 'LINKEDIN', "
    "'INDEED', 'NAUKRI', 'ENRICHER', 'AI_MATCHER')"
)


def _to_local_dt(raw_ts: str, tz: tzinfo | None = None) -> datetime | None:
    """Parse an ISO timestamp and convert it to local or target timezone."""
    try:
        parsed = datetime.fromisoformat(raw_ts.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(tz)


def _local_date_key(raw_ts: str, tz: tzinfo | None = None) -> str | None:
    """Return the local YYYY-MM-DD calendar date key for a stored timestamp."""
    local_dt = _to_local_dt(raw_ts, tz)
    return local_dt.strftime("%Y-%m-%d") if local_dt is not None else None


def _day_sql_window(date_str: str) -> tuple[str, str]:
    """Return buffered SQL bounds (+/-1 day) capturing any timezone offset."""
    target = date.fromisoformat(date_str)
    start_bound = (target - timedelta(days=1)).isoformat()
    end_bound = (target + timedelta(days=2)).isoformat()
    return start_bound, end_bound


def _active_strategy_summary(conn: sqlite3.Connection) -> tuple[str, str]:
    """Build location and strategy directive strings from active profiles."""
    rows = conn.execute(
        "SELECT keywords_json, location FROM search_profiles WHERE active = 1"
    ).fetchall()
    if not rows:
        return (
            "No active target locations",
            "No active target search profiles configured",
        )

    locations: list[str] = []
    directives: list[str] = []
    for row in rows:
        loc = str(row["location"] or "").strip()
        if loc and loc not in locations:
            locations.append(loc)
        try:
            keywords = json.loads(str(row["keywords_json"] or "[]"))
        except json.JSONDecodeError:
            keywords = []
        kw_text = ", ".join(str(k) for k in keywords[:3])
        if kw_text and loc:
            directives.append(f"{kw_text} @ {loc}")
    loc_summary = ", ".join(locations[:3]) if locations else "Global Search"
    directive_text = (
        " | ".join(directives[:3]) if directives else f"Target: {loc_summary}"
    )
    return loc_summary, directive_text


def _group_rows_by_local_date(
    rows: list[sqlite3.Row], col_name: str, tz: tzinfo | None = None
) -> dict[str, list[sqlite3.Row]]:
    """Bucket SQLite rows by converted local YYYY-MM-DD calendar date."""
    grouped: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        key = _local_date_key(str(row[col_name] or ""), tz)
        if key:
            grouped.setdefault(key, []).append(row)
    return grouped


def _build_board_breakdown(
    day_rows: list[sqlite3.Row],
    source: str,
    label: str,
    directive: str,
) -> dict[str, object]:
    """Compute yield, qualified hits, and rejections for one board in a day."""
    board_rows = [r for r in day_rows if str(r["source"] or "").lower() == source]
    approved = [r for r in board_rows if str(r["ai_status"]) == "APPROVED"]
    approved_sorted = sorted(
        approved, key=lambda r: int(r["match_score"] or 0), reverse=True
    )
    rejected = [
        r
        for r in board_rows
        if str(r["ai_status"]) == "REJECTED" or str(r["enrichment_status"]) == "FAILED"
    ]
    return {
        "name": label,
        "source": source,
        "directive": directive,
        "yield": len(board_rows),
        "qualified": len(approved),
        "top_hits": [
            {
                "job_id": str(r["job_id"]),
                "title": str(r["role"]),
                "company": str(r["company"] or "Unknown Company"),
                "url": str(r["direct_job_link"] or r["job_link"]),
                "match_score": int(r["match_score"] or 0),
            }
            for r in approved_sorted[:5]
            if r["match_score"] is not None
        ],
        "rejections": [
            {
                "job_id": str(r["job_id"]),
                "title": str(r["role"]),
                "company": str(r["company"] or "Unknown Company"),
                "reason": str(
                    r["ai_remark"]
                    or (
                        "Description enrichment failed"
                        if str(r["enrichment_status"]) == "FAILED"
                        else "Below AI fit threshold"
                    )
                ),
                "status": "FAILED"
                if str(r["enrichment_status"]) == "FAILED"
                else "DISCARDED",
            }
            for r in rejected[:10]
        ],
    }


def _session_mode_and_status(
    day_logs: list[sqlite3.Row],
    day_rows: list[sqlite3.Row],
    date_str: str,
    is_scheduler_active: bool,
    tz: tzinfo | None = None,
) -> tuple[str, str, str]:
    """Determine session mode, status, and latest local-time timestamp."""
    has_scheduler = any(str(r["source"]).upper() == "SCHEDULER" for r in day_logs)
    mode = "AUTONOMOUS" if has_scheduler else "TACTICAL"
    latest_log = day_logs[0] if day_logs else None
    latest_job_ts = str(day_rows[0]["collected_at"]) if day_rows else None
    raw_start = str(
        (latest_log["timestamp"] if latest_log else None)
        or latest_job_ts
        or f"{date_str}T00:00:00"
    )
    local_dt = _to_local_dt(raw_start, tz)
    start_time = local_dt.isoformat() if local_dt is not None else raw_start
    today_str = datetime.now(tz).astimezone(tz).strftime("%Y-%m-%d")

    msg = str(latest_log["message"]) if latest_log else "Collection sweep completed."
    has_error_log = any(str(r["level"]).upper() == "ERROR" for r in day_logs)
    if is_scheduler_active and date_str == today_str:
        status = "ACTIVE"
    elif (
        (latest_log and "halted" in msg.lower())
        or (not day_rows and has_error_log)
        or (latest_log and str(latest_log["level"]).upper() == "ERROR")
    ):
        status = "HALTED"
    else:
        status = "COMPLETED"
    return mode, status, start_time


def fetch_hunt_sessions(
    db_path: Path | str,
    *,
    is_scheduler_active: bool = False,
    limit: int = 30,
    tz: tzinfo | None = None,
) -> list[dict[str, object]]:
    """Build daily local-time hunt sessions from SQLite jobs, matches, and logs."""
    with get_connection(db_path) as conn:
        loc_summary, directive_text = _active_strategy_summary(conn)
        job_rows = conn.execute(
            """
            SELECT r.job_id, r.source, r.role, r.company, r.job_link,
                   r.direct_job_link, r.enrichment_status, r.ai_status,
                   r.ai_remark, r.collected_at, a.match_score
            FROM raw_job_hunt r
            LEFT JOIN ai_approved_jobs a ON a.job_id = r.job_id
            ORDER BY r.collected_at DESC
            """
        ).fetchall()
        log_rows = conn.execute(
            f"""
            SELECT timestamp, level, source, message FROM logs
            WHERE UPPER(source) IN {_HUNT_SOURCES}
            ORDER BY id DESC
            """
        ).fetchall()

    jobs_by_day = _group_rows_by_local_date(job_rows, "collected_at", tz)
    logs_by_day = _group_rows_by_local_date(log_rows, "timestamp", tz)
    all_dates = sorted(set(jobs_by_day) | set(logs_by_day), reverse=True)[:limit]

    sessions: list[dict[str, object]] = []
    for date_str in all_dates:
        day_rows = jobs_by_day.get(date_str, [])
        day_logs = logs_by_day.get(date_str, [])
        mode, status, start_time = _session_mode_and_status(
            day_logs, day_rows, date_str, is_scheduler_active, tz
        )
        platforms = [
            _build_board_breakdown(day_rows, src, lbl, directive_text)
            for src, lbl in _BOARD_LABELS
        ]
        sessions.append(
            {
                "id": date_str,
                "start_time": start_time,
                "status": status,
                "mode": mode,
                "jobs_scanned": len(day_rows),
                "jobs_enriched": sum(
                    1 for r in day_rows if str(r["enrichment_status"]) == "ENRICHED"
                ),
                "jobs_classified": sum(
                    1
                    for r in day_rows
                    if str(r["ai_status"]) in ("APPROVED", "REJECTED")
                ),
                "matches_found": sum(
                    1 for r in day_rows if str(r["ai_status"]) == "APPROVED"
                ),
                "location": loc_summary,
                "platforms": platforms,
            }
        )
    return sessions


def fetch_hunt_activities(
    db_path: Path | str,
    *,
    limit: int = 100,
    date_prefix: str | None = None,
    tz: tzinfo | None = None,
) -> list[dict[str, object]]:
    """Return persisted agent activity events filtered by local calendar date."""
    with get_connection(db_path) as conn:
        if date_prefix:
            target = date_prefix.strip()
            start_bound, end_bound = _day_sql_window(target)
            rows = conn.execute(
                """
                SELECT id, timestamp, level, source, message FROM logs
                WHERE timestamp >= ? AND timestamp < ?
                ORDER BY id DESC
                """,
                (start_bound, end_bound),
            ).fetchall()
            rows = [
                r for r in rows if _local_date_key(str(r["timestamp"]), tz) == target
            ][:limit]
        else:
            rows = conn.execute(
                """
                SELECT id, timestamp, level, source, message FROM logs
                ORDER BY id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
    return [
        {
            "id": str(row["id"]),
            "timestamp": str(row["timestamp"]),
            "level": str(row["level"]),
            "source": str(row["source"]),
            "message": str(row["message"]),
        }
        for row in rows
    ]
