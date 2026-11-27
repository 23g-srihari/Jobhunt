"""Automated tests for bounded crawl scheduler with slot jitter and blackout rules."""

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from jobhunt_api.modules.collection.scheduler import (
    BoundedCollectionScheduler,
    SchedulerAction,
    SchedulerState,
    SqliteSchedulerStateStore,
    calculate_slot_jitter_seconds,
    get_slot_deadline,
    is_in_afternoon_blackout,
    is_in_night_blackout,
)


def _utc_dt(
    year: int, month: int, day: int, hour: int, minute: int, second: int = 0
) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=UTC)


def _make_clock(dt: datetime) -> Callable[[], datetime]:
    return lambda: dt


def test_slot_jitter_bounds_zero_to_fifteen_minutes() -> None:
    """Offset must strictly stay between 0 and 900 seconds over many random draws."""
    slot = _utc_dt(2026, 11, 15, 9, 0)
    for _ in range(1000):
        jitter = calculate_slot_jitter_seconds(slot)
        assert 0 <= jitter <= 900


def test_scheduled_slot_waits_until_jittered_time() -> None:
    """Scheduler must return WAIT if current time is before the jittered start time."""
    clock_time = _utc_dt(2026, 11, 15, 9, 0)
    scheduler = BoundedCollectionScheduler(
        clock=lambda: clock_time,
        jitter_calculator=lambda _slot: 300,  # 5 minutes jitter
    )
    decision = scheduler.evaluate(clock_time)
    assert decision.action == SchedulerAction.WAIT
    assert decision.wait_seconds == 300.0
    assert decision.slot_id == "2026-11-15:09:00"


def test_scheduled_slot_fires_run_now_when_target_reached() -> None:
    """Scheduler fires RUN_NOW as soon as the jittered target time is reached."""
    slot_start = _utc_dt(2026, 11, 15, 9, 0)
    clock_time = _utc_dt(2026, 11, 15, 9, 5)  # exactly at slot + 5 min jitter
    scheduler = BoundedCollectionScheduler(
        clock=lambda: clock_time,
        jitter_calculator=lambda _slot: 300,
    )
    decision = scheduler.evaluate(clock_time)
    assert decision.action == SchedulerAction.RUN_NOW
    assert decision.slot_id == "2026-11-15:09:00"
    assert decision.deadline == get_slot_deadline(slot_start)


def test_slot_deadline_capped_at_pre_blackout_boundary() -> None:
    """The 15:00 slot must have a hard deadline strictly capped before 16:00:00."""
    slot_15 = _utc_dt(2026, 11, 15, 15, 0)
    deadline = get_slot_deadline(slot_15)
    assert deadline == _utc_dt(2026, 11, 15, 15, 59, 59)


def test_afternoon_blackout_four_to_six_pm_strictly_skipped() -> None:
    """Any evaluation between 16:00 and 18:00 must return SKIP_BLACKOUT."""
    for minute in (0, 30, 59):
        dt_16 = _utc_dt(2026, 11, 15, 16, minute)
        dt_17 = _utc_dt(2026, 11, 15, 17, minute)
        assert is_in_afternoon_blackout(dt_16) is True
        assert is_in_afternoon_blackout(dt_17) is True

        scheduler = BoundedCollectionScheduler(clock=_make_clock(dt_16))
        decision = scheduler.evaluate(dt_16)
        assert decision.action == SchedulerAction.SKIP_BLACKOUT

    # 18:00 is outside blackout
    dt_18 = _utc_dt(2026, 11, 15, 18, 0)
    assert is_in_afternoon_blackout(dt_18) is False


def test_night_blackout_strictly_skipped() -> None:
    """Overnight window between 23:30 and 09:00 returns SKIP_NIGHT_BLACKOUT."""
    dt_midnight = _utc_dt(2026, 11, 15, 2, 0)
    dt_early = _utc_dt(2026, 11, 15, 8, 30)
    assert is_in_night_blackout(dt_midnight) is True
    assert is_in_night_blackout(dt_early) is True

    scheduler = BoundedCollectionScheduler(clock=lambda: dt_midnight)
    decision = scheduler.evaluate(dt_midnight)
    assert decision.action == SchedulerAction.SKIP_NIGHT_BLACKOUT


def test_laptop_sleep_wake_triggers_single_catchup_without_double_run() -> None:
    """When laptop wakes at 13:30 past the 12:00 deadline, fire 1 catch-up run."""
    wake_time = _utc_dt(2026, 11, 15, 13, 30)
    scheduler = BoundedCollectionScheduler(
        clock=lambda: wake_time,
        jitter_calculator=lambda _slot: 0,
    )
    decision = scheduler.evaluate(wake_time)
    assert decision.action == SchedulerAction.CATCHUP_RUN
    assert decision.slot_id == "2026-11-15:12:00"

    # Marking the catchup slot completed prevents any second run
    scheduler.mark_completed(decision.slot_id)
    subsequent_decision = scheduler.evaluate(wake_time + timedelta(minutes=1))
    assert subsequent_decision.action == SchedulerAction.WAIT
    assert subsequent_decision.slot_id == "2026-11-15:15:00"


def test_completed_slot_never_executes_twice() -> None:
    """Once a slot is stamped completed, subsequent evaluations wait for next slot."""
    run_time = _utc_dt(2026, 11, 15, 9, 10)
    state = SchedulerState(last_completed_slot_id="2026-11-15:09:00")
    scheduler = BoundedCollectionScheduler(
        state=state,
        clock=lambda: run_time,
        jitter_calculator=lambda _slot: 0,
    )
    decision = scheduler.evaluate(run_time)
    assert decision.action == SchedulerAction.WAIT
    assert decision.slot_id == "2026-11-15:12:00"


def test_already_running_guard_prevents_concurrent_runs() -> None:
    """In-flight collection runs must block concurrent evaluations."""
    now = _utc_dt(2026, 11, 15, 9, 5)
    scheduler = BoundedCollectionScheduler(
        clock=lambda: now,
        jitter_calculator=lambda _slot: 0,
    )
    scheduler.mark_started()
    decision = scheduler.evaluate(now)
    assert decision.action == SchedulerAction.ALREADY_RUNNING

    scheduler.mark_failed()
    assert scheduler.state.is_running is False


def test_scheduler_respects_regional_timezone_for_slots_and_blackout() -> None:
    """Slots and blackouts evaluate in the injected regional timezone, not UTC."""
    ist = timezone(timedelta(hours=5, minutes=30))
    # 16:15 IST is 10:45 UTC (afternoon blackout in IST, active in UTC)
    ist_blackout = datetime(2026, 11, 15, 16, 15, tzinfo=ist)
    scheduler = BoundedCollectionScheduler(
        clock=lambda: ist_blackout,
        jitter_calculator=lambda _slot: 0,
    )
    decision_blackout = scheduler.evaluate(ist_blackout)
    assert decision_blackout.action == SchedulerAction.SKIP_BLACKOUT

    # 09:05 IST triggers 09:00 regional slot (not 03:35 UTC night blackout)
    ist_morning = datetime(2026, 11, 15, 9, 5, tzinfo=ist)
    decision_morning = scheduler.evaluate(ist_morning)
    assert decision_morning.action == SchedulerAction.RUN_NOW
    assert decision_morning.slot_id == "2026-11-15:09:00"


def test_sqlite_scheduler_state_persists_completed_slot_across_restart(
    tmp_path: Path,
) -> None:
    """Restarting inside the same slot window waits instead of re-running."""
    db_file = tmp_path / "jobhunt.db"
    completed_at = _utc_dt(2026, 11, 15, 12, 6)
    first_scheduler = BoundedCollectionScheduler(
        state_store=SqliteSchedulerStateStore(db_file),
        clock=lambda: completed_at,
        jitter_calculator=lambda _slot: 0,
    )
    assert first_scheduler.evaluate(completed_at).action == SchedulerAction.RUN_NOW
    first_scheduler.mark_completed("2026-11-15:12:00")

    restarted_at = _utc_dt(2026, 11, 15, 12, 20)
    restarted_scheduler = BoundedCollectionScheduler(
        state_store=SqliteSchedulerStateStore(db_file),
        clock=lambda: restarted_at,
        jitter_calculator=lambda _slot: 0,
    )
    decision = restarted_scheduler.evaluate(restarted_at)
    assert decision.action == SchedulerAction.WAIT
    assert decision.slot_id == "2026-11-15:15:00"
    assert restarted_scheduler.state.last_completed_slot_id == "2026-11-15:12:00"
    assert restarted_scheduler.state.last_run_at == completed_at


def test_sqlite_scheduler_state_triggers_catchup_when_slot_missed_after_restart(
    tmp_path: Path,
) -> None:
    """Restarting past a newer slot's deadline runs catch-up once."""
    db_file = tmp_path / "jobhunt.db"
    morning_store = SqliteSchedulerStateStore(db_file)
    morning_store.save_state(
        SchedulerState(
            last_completed_slot_id="2026-11-15:09:00",
            last_run_at=_utc_dt(2026, 11, 15, 9, 4),
            is_running=True,
        )
    )

    reopened_at = _utc_dt(2026, 11, 15, 13, 30)
    reopened_scheduler = BoundedCollectionScheduler(
        state_store=SqliteSchedulerStateStore(db_file),
        clock=lambda: reopened_at,
        jitter_calculator=lambda _slot: 0,
    )
    # Must clear stale in-flight flag from crash before evaluating
    assert reopened_scheduler.state.is_running is False
    decision = reopened_scheduler.evaluate(reopened_at)
    assert decision.action == SchedulerAction.CATCHUP_RUN
    assert decision.slot_id == "2026-11-15:12:00"


def test_sqlite_scheduler_state_recovers_from_corrupt_timestamp(
    tmp_path: Path,
) -> None:
    """Corrupt last_run_at in SQLite falls back cleanly without failing startup."""
    db_file = tmp_path / "jobhunt.db"
    store = SqliteSchedulerStateStore(db_file)
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            "INSERT INTO scheduler_state "
            "(id, last_completed_slot_id, last_run_at, updated_at) "
            "VALUES (1, '2026-11-15:12:00', 'not-a-timestamp', "
            "'2026-11-15T12:00:00Z');"
        )
        conn.commit()

    loaded = store.load_state()
    assert loaded.last_completed_slot_id == "2026-11-15:12:00"
    assert loaded.last_run_at is None
    assert loaded.is_running is False
