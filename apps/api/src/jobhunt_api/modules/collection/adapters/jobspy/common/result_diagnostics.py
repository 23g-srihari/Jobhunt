"""Translate JobSpy DataFrame diagnostics into safe collection diagnostics."""

from collections.abc import Mapping

import pandas as pd

from ....contracts import (
    CollectionError,
    CollectionErrorCategory,
    CollectionWarning,
    JobSourceName,
)


class JobSpyResultDiagnosticsReader:
    """Read only the current source's diagnostics; never expose provider payloads."""

    def __init__(self, source: JobSourceName) -> None:
        self._source = source

    def read_errors(self, frame: pd.DataFrame) -> tuple[CollectionError, ...]:
        """Return sanitized provider errors or an invalid-metadata error."""

        diagnostics = frame.attrs.get("errors", {})
        if not isinstance(diagnostics, Mapping):
            return (
                CollectionError(
                    category=CollectionErrorCategory.INVALID_RESPONSE,
                    message="JobSpy provider error metadata was malformed.",
                ),
            )

        provider_message = diagnostics.get(self._source.value)
        if provider_message is None:
            return ()

        category = self._categorize_error(str(provider_message))
        return (
            CollectionError(
                category=category,
                message=f"{self._source.display_name} reported a collection failure.",
                retryable=self._is_retryable(category),
            ),
        )

    def read_warnings(self, frame: pd.DataFrame) -> tuple[CollectionWarning, ...]:
        """Map known provider warnings to fixed messages; sanitize unknown warnings."""

        diagnostics = frame.attrs.get("warnings", {})
        if not isinstance(diagnostics, Mapping):
            return (
                CollectionWarning(message="JobSpy warning metadata was malformed."),
            )

        provider_messages = diagnostics.get(self._source.value, [])
        if isinstance(provider_messages, str):
            provider_messages = [provider_messages]
        if not isinstance(provider_messages, list):
            return (
                CollectionWarning(message="JobSpy warning metadata was malformed."),
            )
        return tuple(
            self._sanitize_warning(str(message)) for message in provider_messages
        )

    @staticmethod
    def _categorize_error(provider_message: str) -> CollectionErrorCategory:
        normalized_message = provider_message.lower()
        if any(
            indicator in normalized_message
            for indicator in ("429", "406", "rate limit")
        ):
            return CollectionErrorCategory.RATE_LIMITED
        if "403" in normalized_message or "blocked" in normalized_message:
            return CollectionErrorCategory.BLOCKED
        return CollectionErrorCategory.PROVIDER_ERROR

    @staticmethod
    def _is_retryable(category: CollectionErrorCategory) -> bool:
        return category in {
            CollectionErrorCategory.RATE_LIMITED,
            CollectionErrorCategory.PROVIDER_ERROR,
        }

    def _sanitize_warning(self, provider_message: str) -> CollectionWarning:
        supported_messages = {
            "is_remote isn't supported, ignoring it": (
                f"{self._source.display_name} ignored the remote-only filter."
            ),
            "job_type isn't supported, ignoring it": (
                f"{self._source.display_name} ignored the job-type filter."
            ),
        }
        return CollectionWarning(
            message=supported_messages.get(
                provider_message,
                "JobSpy reported a non-fatal provider warning.",
            )
        )
