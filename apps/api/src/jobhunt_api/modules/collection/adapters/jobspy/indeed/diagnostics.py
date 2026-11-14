"""Capture Indeed job-card failures that JobSpy exposes only through logging."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from ....contracts import CollectionError, CollectionErrorCategory

_JOBSPY_INDEED_LOGGER = "jobspy.indeed"
_SKIPPED_JOB_PREFIX = "skipping job:"


class IndeedLogDiagnostics:
    """Count skipped records without retaining provider response/log payloads."""

    def __init__(self) -> None:
        self.skipped_job_count = 0


class _IndeedDiagnosticLogHandler(logging.Handler):
    def __init__(self, diagnostics: IndeedLogDiagnostics) -> None:
        super().__init__(level=logging.WARNING)
        self._diagnostics = diagnostics

    def emit(self, record: logging.LogRecord) -> None:
        if record.getMessage().startswith(_SKIPPED_JOB_PREFIX):
            self._diagnostics.skipped_job_count += 1


@contextmanager
def capture_indeed_log_diagnostics(
    diagnostics: IndeedLogDiagnostics,
) -> Iterator[None]:
    """Capture one synchronous Indeed scrape; restore logger state on every exit."""

    logger = logging.getLogger(_JOBSPY_INDEED_LOGGER)
    previous_level = logger.level
    previous_propagation = logger.propagate
    handler = _IndeedDiagnosticLogHandler(diagnostics)
    logger.addHandler(handler)
    logger.setLevel(logging.WARNING)
    logger.propagate = False
    try:
        yield
    finally:
        logger.removeHandler(handler)
        handler.close()
        logger.setLevel(previous_level)
        logger.propagate = previous_propagation


def convert_log_diagnostics_to_errors(
    diagnostics: IndeedLogDiagnostics,
) -> tuple[CollectionError, ...]:
    """Return incomplete-coverage errors for records skipped by JobSpy."""

    if not diagnostics.skipped_job_count:
        return ()
    return (
        CollectionError(
            category=CollectionErrorCategory.INVALID_RESPONSE,
            message=(
                f"Indeed skipped {diagnostics.skipped_job_count} job record(s) "
                "because parsing failed."
            ),
        ),
    )
