"""Shared one-search orchestration for composed JobSpy source adapters."""

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import datetime

import pandas as pd

from ....contracts import (
    CollectionError,
    CollectionErrorCategory,
    JobCollectionResult,
    JobSourceName,
)
from .batch_mapper import JobSpyBatchMapper
from .job_posting_mapper import JobSpyJobPostingMapper
from .result_diagnostics import JobSpyResultDiagnosticsReader


class JobSpyCollectionRunner:
    """Run provider-specific fetch/diagnostics through one common result pipeline."""

    def __init__(self, batch_mapper: JobSpyBatchMapper | None = None) -> None:
        self._batch_mapper = batch_mapper or JobSpyBatchMapper(JobSpyJobPostingMapper())

    def run(
        self,
        *,
        source: JobSourceName,
        collected_at: datetime,
        fetch_jobs: Callable[[], pd.DataFrame],
        capture_diagnostics: (Callable[[], AbstractContextManager[None]] | None) = None,
        convert_diagnostics: (Callable[[], tuple[CollectionError, ...]] | None) = None,
    ) -> JobCollectionResult:
        """Return a partial result whenever a provider/record failure is detected."""
        diagnostics_scope = capture_diagnostics or _empty_diagnostics_scope
        diagnostics_converter = convert_diagnostics or _no_errors
        if collected_at.tzinfo is None or collected_at.utcoffset() is None:
            return _adapter_failure("Collection clock returned a naive timestamp.")

        try:
            with diagnostics_scope():
                jobs_frame = fetch_jobs()
        except TimeoutError as exc:
            return _adapter_failure(
                f"{source.display_name} collection timed out before results arrived "
                f"{_safe_error_hint(exc)}.",
                retryable=True,
            )
        except Exception as exc:
            if _is_rate_limited_exception(exc):
                return _rate_limited_failure(
                    f"{source.display_name} received rate-limit throttle (HTTP 429) "
                    f"{_safe_error_hint(exc)}."
                )
            return _adapter_failure(
                f"{source.display_name} collection failed before results arrived "
                f"{_safe_error_hint(exc)}."
            )

        if not isinstance(jobs_frame, pd.DataFrame):
            return _adapter_failure("JobSpy client returned an invalid result type.")

        return self._assemble_result(
            jobs_frame=jobs_frame,
            source=source,
            collected_at=collected_at,
            additional_errors=diagnostics_converter(),
        )

    def _assemble_result(
        self,
        *,
        jobs_frame: pd.DataFrame,
        source: JobSourceName,
        collected_at: datetime,
        additional_errors: tuple[CollectionError, ...],
    ) -> JobCollectionResult:
        postings, record_errors = self._batch_mapper.map_batch(
            jobs_frame,
            source=source,
            collected_at=collected_at,
        )
        diagnostics_reader = JobSpyResultDiagnosticsReader(source)
        return JobCollectionResult(
            jobs=postings,
            errors=(
                *record_errors,
                *diagnostics_reader.read_errors(jobs_frame),
                *additional_errors,
            ),
            warnings=diagnostics_reader.read_warnings(jobs_frame),
        )


@contextmanager
def _empty_diagnostics_scope() -> Iterator[None]:
    yield


def _no_errors() -> tuple[CollectionError, ...]:
    return ()


def _safe_error_hint(exc: Exception) -> str:
    """Return exception class and HTTP status without leaking raw payloads."""
    status = getattr(exc, "status_code", None) or getattr(
        getattr(exc, "response", None), "status_code", None
    )
    if status is not None:
        return f"[{exc.__class__.__name__}, HTTP {status}]"
    return f"[{exc.__class__.__name__}]"


def _is_rate_limited_exception(exc: Exception) -> bool:
    message = str(exc).lower()
    if any(
        term in message
        for term in ("429", "too many requests", "rate limit", "throttl")
    ):
        return True
    status_code = getattr(exc, "status_code", None) or getattr(
        getattr(exc, "response", None), "status_code", None
    )
    return status_code == 429


def _rate_limited_failure(message: str) -> JobCollectionResult:
    return JobCollectionResult(
        errors=(
            CollectionError(
                category=CollectionErrorCategory.RATE_LIMITED,
                message=message,
                retryable=True,
            ),
        ),
    )


def _adapter_failure(message: str, *, retryable: bool = False) -> JobCollectionResult:
    return JobCollectionResult(
        errors=(
            CollectionError(
                category=CollectionErrorCategory.ADAPTER_ERROR,
                message=message,
                retryable=retryable,
            ),
        ),
    )
