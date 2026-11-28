"""SQLite persistence and time-windowed aggregation for AI token usage."""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .database import get_connection


@dataclass(frozen=True, slots=True)
class TokenUsageEntry:
    """One AI evaluation token, cache hit, and cost record for SQLite."""

    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float = 0.0
    cached_tokens: int = 0
    recorded_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ModelUsageSummary:
    """Per-model aggregated token counts, cache savings, and USD spend."""

    model: str
    is_free: bool
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    total_tokens: int
    requests: int
    cost_usd: float = 0.0


@dataclass(frozen=True, slots=True)
class TokenUsagePeriodSummary:
    """Aggregated token counts, cost, cache hits, and per-model breakdown."""

    input_tokens: int
    cached_tokens: int
    output_tokens: int
    total_tokens: int
    requests: int
    cost_usd: float = 0.0
    by_model: tuple[ModelUsageSummary, ...] = ()


@dataclass(frozen=True, slots=True)
class TokenUsageBreakdown:
    """Complete Daily, Monthly, Yearly, and All-Time AI token usage breakdown."""

    daily: TokenUsagePeriodSummary
    monthly: TokenUsagePeriodSummary
    yearly: TokenUsagePeriodSummary
    all_time: TokenUsagePeriodSummary
    last_model: str | None = None
    last_recorded_at: str | None = None


def _utc_bounds(reference: datetime | None = None) -> tuple[str, str, str]:
    now_utc = (reference or datetime.now(UTC)).astimezone(UTC)
    day_start = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = day_start.replace(day=1)
    year_start = month_start.replace(month=1)
    return day_start.isoformat(), month_start.isoformat(), year_start.isoformat()


def _query_window_models(
    conn: sqlite3.Connection,
    since_iso: str | None = None,
) -> tuple[ModelUsageSummary, ...]:
    where_clause = (
        "" if since_iso is None else "WHERE julianday(recorded_at) >= julianday(?)"
    )
    params: tuple[str, ...] = () if since_iso is None else (since_iso,)
    rows = conn.execute(
        f"""
        SELECT
            model,
            COALESCE(SUM(input_tokens), 0) AS inp,
            COALESCE(SUM(cached_tokens), 0) AS cached,
            COALESCE(SUM(output_tokens), 0) AS outp,
            COALESCE(SUM(cost_usd), 0.0) AS spend,
            COUNT(*) AS cnt
        FROM ai_token_usage
        {where_clause}
        GROUP BY model
        ORDER BY cnt DESC, (inp + outp) DESC, model ASC;
        """,
        params,
    ).fetchall()
    models: list[ModelUsageSummary] = []
    for row in rows:
        name = str(row["model"])
        inp = int(row["inp"])
        cached = int(row["cached"])
        outp = int(row["outp"])
        spend = round(max(0.0, float(row["spend"])), 6)
        cnt = int(row["cnt"])
        is_free = (
            name.endswith(":free")
            or name == "openrouter/free"
            or (spend == 0.0 and "free" in name.lower())
        )
        models.append(
            ModelUsageSummary(
                model=name,
                is_free=is_free,
                input_tokens=inp,
                cached_tokens=cached,
                output_tokens=outp,
                total_tokens=inp + outp,
                requests=cnt,
                cost_usd=spend,
            )
        )
    return tuple(models)


def _query_window(
    conn: sqlite3.Connection,
    since_iso: str | None = None,
) -> TokenUsagePeriodSummary:
    by_model = _query_window_models(conn, since_iso)
    inp = sum(m.input_tokens for m in by_model)
    cached = sum(m.cached_tokens for m in by_model)
    outp = sum(m.output_tokens for m in by_model)
    cnt = sum(m.requests for m in by_model)
    spend = round(sum(m.cost_usd for m in by_model), 6)
    return TokenUsagePeriodSummary(
        input_tokens=inp,
        cached_tokens=cached,
        output_tokens=outp,
        total_tokens=inp + outp,
        requests=cnt,
        cost_usd=spend,
        by_model=by_model,
    )


def insert_token_usage(db_path: Path, entry: TokenUsageEntry) -> None:
    """Persist one OpenRouter completion's token counts, cache hits, and USD cost."""
    safe_model = entry.model.strip() or "unknown"
    safe_input = max(0, int(entry.input_tokens))
    safe_cached = min(safe_input, max(0, int(entry.cached_tokens)))
    safe_output = max(0, int(entry.output_tokens))
    safe_cost = round(max(0.0, float(entry.cost_usd)), 6)
    ts_iso = (entry.recorded_at or datetime.now(UTC)).astimezone(UTC).isoformat()
    query = """
    INSERT INTO ai_token_usage (
        model, input_tokens, cached_tokens, output_tokens, cost_usd, recorded_at
    ) VALUES (?, ?, ?, ?, ?, ?);
    """
    with get_connection(db_path) as conn:
        conn.execute(
            query,
            (safe_model, safe_input, safe_cached, safe_output, safe_cost, ts_iso),
        )
        conn.commit()


def fetch_token_usage_breakdown(
    db_path: Path,
    *,
    reference_now: datetime | None = None,
) -> TokenUsageBreakdown:
    """Aggregate UTC daily, monthly, yearly, and all-time AI token counts."""
    day_iso, month_iso, year_iso = _utc_bounds(reference_now)
    with get_connection(db_path) as conn:
        daily = _query_window(conn, day_iso)
        monthly = _query_window(conn, month_iso)
        yearly = _query_window(conn, year_iso)
        all_time = _query_window(conn, None)
        latest = conn.execute(
            """
            SELECT model, recorded_at
            FROM ai_token_usage
            ORDER BY julianday(recorded_at) DESC, id DESC
            LIMIT 1;
            """
        ).fetchone()
    return TokenUsageBreakdown(
        daily=daily,
        monthly=monthly,
        yearly=yearly,
        all_time=all_time,
        last_model=str(latest["model"]) if latest else None,
        last_recorded_at=str(latest["recorded_at"]) if latest else None,
    )
