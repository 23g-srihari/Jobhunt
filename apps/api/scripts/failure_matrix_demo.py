"""Print the bootstrap failure matrix against three deterministic fake boards.

Example from the repository root:
    .venv/Scripts/python apps/api/scripts/failure_matrix_demo.py
"""

import sys
from datetime import UTC, datetime, timedelta

from jobhunt_api.modules.collection.contracts import (
    JobCollectionResult,
    JobSearchRequest,
    JobSourceName,
    SearchKeywords,
    SearchProfile,
)
from jobhunt_api.modules.collection.planning import (
    CollectionMode,
    CollectionPlanner,
    InMemoryCollectionStateStore,
    PlannedCollectionService,
    SearchUnitState,
)

BOOTSTRAP_WINDOW_DAYS = 15
INCREMENTAL_GAP_HOURS = 2
RECOVERY_GAP_HOURS = 1
SEARCH_TERM = "Python"
LOCATION = "Bengaluru"
COUNTRY_CODE = "india"


class ManualClock:
    """A clock the scenario can advance on demand."""

    def __init__(self, start: datetime) -> None:
        self._now = start

    def __call__(self) -> datetime:
        return self._now

    def advance(self, hours: int) -> None:
        self._now += timedelta(hours=hours)


class FakeBoard:
    """A board that fails or returns a clean empty result on demand."""

    def __init__(self, source_name: JobSourceName) -> None:
        self._source_name = source_name
        self.failing = False

    @property
    def source_name(self) -> JobSourceName:
        return self._source_name

    def collect_jobs(self, _search_request: JobSearchRequest) -> JobCollectionResult:
        if self.failing:
            raise RuntimeError(f"{self._source_name.value} is unavailable.")
        return JobCollectionResult(jobs=())


def build_profile() -> SearchProfile:
    return SearchProfile(
        name="Failure matrix",
        keywords_list=(SearchKeywords(keywords=SEARCH_TERM),),
        location=LOCATION,
        country_code=COUNTRY_CODE,
    )


def describe_sources(sources: frozenset[JobSourceName] | None) -> str:
    if not sources:
        return "-"
    return ",".join(sorted(source.value for source in sources))


def describe_state(state: SearchUnitState | None) -> tuple[str, str, str]:
    if state is None:
        return "-", "-", "no"
    return (
        describe_sources(state.completed_sources),
        describe_sources(state.pending_sources),
        "yes" if state.has_bootstrapped else "no",
    )


def describe_plan(
    plan_unit_mode: CollectionMode, hours_old: int, sources: frozenset[JobSourceName]
) -> tuple[str, str, str]:
    return plan_unit_mode.value, f"{hours_old}h", describe_sources(sources)


def render_table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    widths = [
        max(len(header), *(len(row[index]) for row in rows))
        for index, header in enumerate(headers)
    ]
    template = "  ".join(f"{{:<{width}}}" for width in widths)
    lines = [template.format(*headers), template.format(*("-" * w for w in widths))]
    lines.extend(template.format(*row) for row in rows)
    return "\n".join(lines)


def run_failure_case(
    failing_boards: set[JobSourceName],
    clock: ManualClock,
) -> tuple[list[tuple[str, ...]], SearchUnitState | None]:
    boards = {name: FakeBoard(name) for name in JobSourceName}
    for name in failing_boards:
        boards[name].failing = True
    store = InMemoryCollectionStateStore()
    service = PlannedCollectionService(
        collectors=tuple(boards[name] for name in JobSourceName),
        state_store=store,
        clock=clock,
    )
    planner = CollectionPlanner(store, clock=clock)
    profile = build_profile()

    plan = planner.plan((profile,))
    result = service.execute(plan)
    unit_id = plan.units[0].unit.unit_id
    state = store.get_state(unit_id)

    next_plan = planner.plan((profile,))
    next_unit = next_plan.units[0]
    completed, pending, bootstrapped = describe_state(state)

    row = (
        f"{len(failing_boards)} of {len(JobSourceName)}",
        result.unit_outcomes[0].status.value,
        completed,
        pending,
        bootstrapped,
        *describe_plan(
            next_unit.mode,
            next_unit.hours_old,
            next_unit.sources_to_collect,
        ),
    )
    return [row], state


def run_recovery_case(clock: ManualClock) -> list[tuple[str, ...]]:
    boards = {name: FakeBoard(name) for name in JobSourceName}
    boards[JobSourceName.LINKEDIN].failing = True
    store = InMemoryCollectionStateStore()
    service = PlannedCollectionService(
        collectors=tuple(boards[name] for name in JobSourceName),
        state_store=store,
        clock=clock,
    )
    planner = CollectionPlanner(store, clock=clock)
    profile = build_profile()

    first_plan = planner.plan((profile,))
    service.execute(first_plan)
    unit_id = first_plan.units[0].unit.unit_id

    boards[JobSourceName.LINKEDIN].failing = False
    clock.advance(RECOVERY_GAP_HOURS)
    retry_plan = planner.plan((profile,))
    retry_result = service.execute(retry_plan)
    recovered_state = store.get_state(unit_id)

    after_retry_plan = planner.plan((profile,))
    after_retry_unit = after_retry_plan.units[0]
    clock.advance(INCREMENTAL_GAP_HOURS)
    settled_plan = planner.plan((profile,))
    settled_unit = settled_plan.units[0]
    completed, pending, bootstrapped = describe_state(recovered_state)

    return [
        (
            "retry after 1 of 3",
            retry_result.unit_outcomes[0].status.value,
            completed,
            pending,
            bootstrapped,
            *describe_plan(
                after_retry_unit.mode,
                after_retry_unit.hours_old,
                after_retry_unit.sources_to_collect,
            ),
        ),
        (
            f"settled after {INCREMENTAL_GAP_HOURS}h",
            "-",
            completed,
            pending,
            bootstrapped,
            *describe_plan(
                settled_unit.mode,
                settled_unit.hours_old,
                settled_unit.sources_to_collect,
            ),
        ),
    ]


def run_incremental_failure_case(clock: ManualClock) -> list[tuple[str, ...]]:
    boards = {name: FakeBoard(name) for name in JobSourceName}
    store = InMemoryCollectionStateStore()
    service = PlannedCollectionService(
        collectors=tuple(boards[name] for name in JobSourceName),
        state_store=store,
        clock=clock,
    )
    planner = CollectionPlanner(store, clock=clock)
    profile = build_profile()

    bootstrap_plan = planner.plan((profile,))
    service.execute(bootstrap_plan)
    unit_id = bootstrap_plan.units[0].unit.unit_id

    clock.advance(INCREMENTAL_GAP_HOURS)
    boards[JobSourceName.LINKEDIN].failing = True
    incremental_plan = planner.plan((profile,))
    incremental_result = service.execute(incremental_plan)
    state = store.get_state(unit_id)

    next_plan = planner.plan((profile,))
    next_unit = next_plan.units[0]
    completed, pending, bootstrapped = describe_state(state)

    return [
        (
            "incremental, 1 of 3",
            incremental_result.unit_outcomes[0].status.value,
            completed,
            pending,
            bootstrapped,
            *describe_plan(
                next_unit.mode,
                next_unit.hours_old,
                next_unit.sources_to_collect,
            ),
        )
    ]


def main() -> int:
    start = datetime(2026, 1, 5, 6, 0, tzinfo=UTC)
    headers = (
        "case",
        "run status",
        "completed",
        "pending",
        "bootstrapped",
        "next mode",
        "next window",
        "next sources",
    )

    bootstrap_rows: list[tuple[str, ...]] = []
    recovery_rows: list[tuple[str, ...]] = []
    for failing in (
        {JobSourceName.LINKEDIN},
        {JobSourceName.LINKEDIN, JobSourceName.INDEED},
        frozenset(JobSourceName),
    ):
        clock = ManualClock(start)
        rows, _state = run_failure_case(set(failing), clock)
        bootstrap_rows.extend(rows)

    recovery_rows.extend(run_recovery_case(ManualClock(start)))
    incremental_rows = run_incremental_failure_case(ManualClock(start))

    print(f"Bootstrap failure matrix ({BOOTSTRAP_WINDOW_DAYS}-day window)")
    print(render_table(headers, bootstrap_rows + recovery_rows))
    print()
    print("Incremental failure matrix")
    print(render_table(headers, incremental_rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
