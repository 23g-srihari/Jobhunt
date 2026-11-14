"""Capture failure categories that pinned JobSpy exposes only through logging."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from ....contracts import CollectionError, CollectionErrorCategory

_JOBSPY_LINKEDIN_LOGGER = "jobspy.linkedin"
_SKIPPED_JOB_PREFIX = "skipping job:"
_AMBIGUOUS_PAGE_PREFIX = "empty page at start="
_DESCRIPTION_FAILURE_PREFIX = "job "


class LinkedInLogDiagnostics:
    """Count known diagnostic events without retaining raw provider log messages."""

    def __init__(self) -> None:
        self.skipped_job_count = 0
        self.has_ambiguous_empty_page = False
        self.description_failure_count = 0


class _LinkedInDiagnosticLogHandler(logging.Handler):
    def __init__(self, diagnostics: LinkedInLogDiagnostics) -> None:
        super().__init__(level=logging.WARNING)
        self._diagnostics = diagnostics

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if message.startswith(_SKIPPED_JOB_PREFIX):
            self._diagnostics.skipped_job_count += 1
        elif message.startswith(_AMBIGUOUS_PAGE_PREFIX):
            self._diagnostics.has_ambiguous_empty_page = True
        elif message.startswith(_DESCRIPTION_FAILURE_PREFIX):
            self._diagnostics.description_failure_count += 1


@contextmanager
def capture_linkedin_log_diagnostics(
    diagnostics: LinkedInLogDiagnostics,
) -> Iterator[None]:
    """Capture one synchronous LinkedIn scrape; remove the handler on every exit."""

    logger = logging.getLogger(_JOBSPY_LINKEDIN_LOGGER)
    previous_level = logger.level
    previous_propagation = logger.propagate
    handler = _LinkedInDiagnosticLogHandler(diagnostics)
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
    diagnostics: LinkedInLogDiagnostics,
) -> tuple[CollectionError, ...]:
    """Convert captured counts into safe incomplete-coverage errors."""

    errors: list[CollectionError] = []
    if diagnostics.skipped_job_count:
        errors.append(
            CollectionError(
                category=CollectionErrorCategory.INVALID_RESPONSE,
                message=(
                    f"LinkedIn skipped {diagnostics.skipped_job_count} job record(s) "
                    "because parsing failed."
                ),
            )
        )
    if diagnostics.has_ambiguous_empty_page:
        errors.append(
            CollectionError(
                category=CollectionErrorCategory.PROVIDER_ERROR,
                message=(
                    "LinkedIn returned an ambiguous terminal page; "
                    "coverage is incomplete."
                ),
                retryable=True,
            )
        )
    if diagnostics.description_failure_count:
        errors.append(
            CollectionError(
                category=CollectionErrorCategory.PROVIDER_ERROR,
                message=(
                    "LinkedIn description enrichment failed for "
                    f"{diagnostics.description_failure_count} job(s)."
                ),
                retryable=True,
            )
        )
    return tuple(errors)
