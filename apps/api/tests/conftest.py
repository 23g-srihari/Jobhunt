"""Deterministic test data and fake external clients."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pandas as pd
import pytest

from jobhunt_api.modules.collection.contracts import JobSearchRequest
from tests.fixtures.linkedin_job_rows import linkedin_row

FIXED_COLLECTED_AT = datetime(2026, 11, 13, 12, 30, tzinfo=UTC)


@pytest.fixture
def job_search_request() -> JobSearchRequest:
    return JobSearchRequest(
        role="Python Developer",
        location="Bengaluru",
        hours_old=336,
        results_wanted=20,
    )


@pytest.fixture
def fixed_clock() -> Callable[[], datetime]:
    return lambda: FIXED_COLLECTED_AT


def make_jobspy_frame(
    rows: list[dict[str, Any]],
    *,
    errors: dict[str, str] | None = None,
    warnings: dict[str, list[str]] | None = None,
) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    frame.attrs["errors"] = errors or {}
    frame.attrs["warnings"] = warnings or {}
    return frame


@pytest.fixture
def jobspy_frame() -> Callable[..., pd.DataFrame]:
    def create_frame(**kwargs: Any) -> pd.DataFrame:
        return make_jobspy_frame(**kwargs)

    return create_frame


@pytest.fixture
def valid_jobspy_frame() -> pd.DataFrame:
    return make_jobspy_frame([linkedin_row()])
