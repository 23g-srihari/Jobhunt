"""Verification script for Step 6: Bounded Scheduler with Slot Jitter & Strict Blackout."""

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Add project root to sys.path
root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir / "apps" / "api" / "src"))

from jobhunt_api.modules.collection.scheduler import (
    BoundedCollectionScheduler,
    SchedulerAction,
    calculate_slot_jitter_seconds,
    get_slot_deadline,
    is_in_afternoon_blackout,
    is_in_night_blackout,
)


def _utc(hour: int, minute: int) -> datetime:
    return datetime(2026, 11, 15, hour, minute, 0, tzinfo=UTC)


def main() -> None:
    print("=" * 80)
    print(" STEP 6 VERIFICATION: BOUNDED SCHEDULER, SLOT JITTER & STRICT BLACKOUT")
    print("=" * 80)

    # 1. Jitter Bounds Check
    print("\n--- 1. Slot Jitter Bounds (Strictly 0 to 15 Minutes) ---")
    slot = _utc(9, 0)
    samples = [calculate_slot_jitter_seconds(slot) for _ in range(1000)]
    min_jitter = min(samples)
    max_jitter = max(samples)
    print(f"  Sampled 1,000 random offsets: Min={min_jitter}s ({min_jitter/60:.1f}m), Max={max_jitter}s ({max_jitter/60:.1f}m)")
    assert 0 <= min_jitter and max_jitter <= 900, "Jitter breached 0-15m bounds!"
    print("  [CHECK 1] Slot Jitter Strictly Bounded [0, 15m] -> PASS")

    # 2. Afternoon Blackout (16:00 - 18:00) Check
    print("\n--- 2. Afternoon Blackout Enforcement (16:00 - 18:00) ---")
    for minute in (0, 30, 59):
        test_time = _utc(16, minute)
        scheduler = BoundedCollectionScheduler(clock=lambda t=test_time: t)
        decision = scheduler.evaluate(test_time)
        print(f"  Time {test_time.strftime('%H:%M')} -> Action: {decision.action.value} ({decision.reason})")
        assert decision.action == SchedulerAction.SKIP_BLACKOUT
    print("  [CHECK 2] 16:00 - 18:00 Afternoon Blackout Strictly Skipped -> PASS")

    # 3. Pre-Blackout Hard Deadline Check
    print("\n--- 3. Pre-Blackout Hard Deadline Protection ---")
    slot_15 = _utc(15, 0)
    deadline = get_slot_deadline(slot_15)
    print(f"  15:00 Slot Run Deadline: {deadline.strftime('%H:%M:%S')} (Strictly halts before 16:00:00)")
    assert deadline == _utc(15, 59).replace(second=59)
    print("  [CHECK 3] Pre-Blackout Run Stops Before 16:00:00 -> PASS")

    # 4. Overnight Blackout (23:30 - 09:00) Check
    print("\n--- 4. Overnight Blackout (23:30 - 09:00) ---")
    night_times = (_utc(23, 45), _utc(2, 0), _utc(8, 30))
    for t in night_times:
        scheduler = BoundedCollectionScheduler(clock=lambda dt=t: dt)
        decision = scheduler.evaluate(t)
        print(f"  Time {t.strftime('%H:%M')} -> Action: {decision.action.value} ({decision.reason})")
        assert decision.action == SchedulerAction.SKIP_NIGHT_BLACKOUT
    print("  [CHECK 4] Overnight Blackout Strictly Skipped -> PASS")

    # 5. Laptop Sleep & Wake-up Catch-Up Check
    print("\n--- 5. Laptop Sleep Catch-Up (Zero Double Crawling) ---")
    wake_time = _utc(13, 30)  # Laptop was shut from morning and opened at 1:30 PM
    scheduler = BoundedCollectionScheduler(clock=lambda: wake_time, jitter_calculator=lambda _: 0)
    decision = scheduler.evaluate(wake_time)
    print(f"  Laptop woke at 13:30 -> Action: {decision.action.value} for missed slot {decision.slot_id}")
    assert decision.action == SchedulerAction.CATCHUP_RUN
    assert decision.slot_id == "2026-11-15:12:00"

    # Mark completed and evaluate next minute
    scheduler.mark_completed(decision.slot_id)
    subsequent = scheduler.evaluate(wake_time + timedelta(minutes=1))
    print(f"  Next evaluation at 13:31 -> Action: {subsequent.action.value} (Waiting for {subsequent.slot_id})")
    assert subsequent.action == SchedulerAction.WAIT
    assert subsequent.slot_id == "2026-11-15:15:00"
    print("  [CHECK 5] Single Catch-up Fired, Double Run Prevented -> PASS")

    # 6. Single-Flight Concurrency Guard
    print("\n--- 6. Single-Flight In-Progress Lock ---")
    now = _utc(9, 5)
    scheduler = BoundedCollectionScheduler(clock=lambda: now, jitter_calculator=lambda _: 0)
    scheduler.mark_started()
    in_flight_decision = scheduler.evaluate(now)
    print(f"  Concurrent trigger while running -> Action: {in_flight_decision.action.value}")
    assert in_flight_decision.action == SchedulerAction.ALREADY_RUNNING
    scheduler.mark_failed()
    print("  [CHECK 6] In-Progress Lock Eliminates Overlapping Scrapes -> PASS")

    print("\n" + "=" * 80)
    print(" ALL STEP 6 SCHEDULER INVARIANTS VERIFIED SUCCESSFULLY!")
    print("=" * 80)


if __name__ == "__main__":
    main()
