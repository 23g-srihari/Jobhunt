"""Capture Naukri job/enrichment failures exposed only through JobSpy logging."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from ....contracts import CollectionError, CollectionErrorCategory

_JOBSPY_NAUKRI_LOGGER = "jobspy.naukri"
_SKIPPED_JOB_PREFIX = "skipping job:"
_DESCRIPTION_FAILURE_PREFIX = "job "


class NaukriLogDiagnostics:
    """Count known Naukri failures without retaining provider payload text."""

    def __init__(self) -> None:
        self.skipped_job_count = 0
        self.description_failure_count = 0


class _NaukriDiagnosticLogHandler(logging.Handler):
    def __init__(self, diagnostics: NaukriLogDiagnostics) -> None:
        super().__init__(level=logging.WARNING)
        self._diagnostics = diagnostics

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if message.startswith(_SKIPPED_JOB_PREFIX):
            self._diagnostics.skipped_job_count += 1
        elif message.startswith(_DESCRIPTION_FAILURE_PREFIX):
            self._diagnostics.description_failure_count += 1


@contextmanager
def capture_naukri_log_diagnostics(
    diagnostics: NaukriLogDiagnostics,
) -> Iterator[None]:
    """Capture one synchronous Naukri scrape; restore logger state on every exit."""

    logger = logging.getLogger(_JOBSPY_NAUKRI_LOGGER)
    previous_level = logger.level
    previous_propagation = logger.propagate
    handler = _NaukriDiagnosticLogHandler(diagnostics)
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
    diagnostics: NaukriLogDiagnostics,
) -> tuple[CollectionError, ...]:
    """Translate skipped-row and enrichment counts into incomplete-result errors."""

    errors: list[CollectionError] = []
    if diagnostics.skipped_job_count:
        errors.append(
            CollectionError(
                category=CollectionErrorCategory.INVALID_RESPONSE,
                message=(
                    f"Naukri skipped {diagnostics.skipped_job_count} job record(s) "
                    "because parsing failed."
                ),
            )
        )
    if diagnostics.description_failure_count:
        errors.append(
            CollectionError(
                category=CollectionErrorCategory.PROVIDER_ERROR,
                message=(
                    "Naukri description enrichment failed for "
                    f"{diagnostics.description_failure_count} job(s)."
                ),
                retryable=True,
            )
        )
    return tuple(errors)
