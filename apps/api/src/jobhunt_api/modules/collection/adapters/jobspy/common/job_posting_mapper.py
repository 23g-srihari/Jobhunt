"""Map one JobSpy row into the provider-independent discovered-job contract."""

from collections.abc import Mapping
from datetime import date, datetime

from pydantic import HttpUrl, ValidationError

from ....contracts import (
    DiscoveredJobPosting,
    InvalidJobPostingError,
    JobSourceName,
    build_job_identifier,
)
from .scalar_values import read_optional_scalar
from .url_canonicalizer import canonicalize_job_url, validate_https_url


class JobSpyJobPostingMapper:
    """Validate and translate provider rows; no network or DataFrame orchestration."""

    def map_job_posting(
        self,
        provider_record: Mapping[str, object],
        *,
        source: JobSourceName,
        collected_at: datetime,
    ) -> DiscoveredJobPosting:
        """Return a normalized posting or raise InvalidJobPostingError."""

        canonical_job_url = canonicalize_job_url(
            self._read_required_url(provider_record, "job_url", source), source
        )
        direct_job_url = self._read_optional_url(
            provider_record.get("job_url_direct"), source
        )

        try:
            return DiscoveredJobPosting(
                job_id=build_job_identifier(source, canonical_job_url),
                source=source,
                company=self._read_optional_text(
                    provider_record.get("company"), "company", source
                ),
                role=self._read_required_text(
                    provider_record.get("title"), "title", source
                ),
                location=self._read_optional_text(
                    provider_record.get("location"), "location", source
                ),
                job_link=HttpUrl(canonical_job_url),
                direct_job_link=HttpUrl(direct_job_url) if direct_job_url else None,
                date_posted=self._read_optional_date(
                    provider_record.get("date_posted"), source
                ),
                description=self._read_optional_text(
                    provider_record.get("description"), "description", source
                ),
                is_remote=self._read_optional_remote(
                    provider_record.get("is_remote"), source
                ),
                collected_at=collected_at,
            )
        except ValidationError as error:
            raise InvalidJobPostingError(source, "Domain validation failed.") from error

    def _read_required_url(
        self,
        provider_record: Mapping[str, object],
        field_name: str,
        source: JobSourceName,
    ) -> str:
        raw_url = self._read_required_text(
            provider_record.get(field_name), field_name, source
        )
        return validate_https_url(raw_url, source)

    def _read_optional_url(self, value: object, source: JobSourceName) -> str | None:
        raw_url = self._read_optional_text(value, "job_url_direct", source)
        return validate_https_url(raw_url, source) if raw_url else None

    def _read_required_text(
        self, value: object, field_name: str, source: JobSourceName
    ) -> str:
        text = self._read_optional_text(value, field_name, source)
        if not text:
            raise InvalidJobPostingError(
                source, f"Missing required field: {field_name}."
            )
        return text

    def _read_optional_text(
        self, value: object, field_name: str, source: JobSourceName
    ) -> str | None:
        scalar = read_optional_scalar(value, field_name, source)
        if scalar is None:
            return None
        if not isinstance(scalar, str):
            raise InvalidJobPostingError(
                source, f"{field_name} must be text or missing."
            )
        return scalar.strip()

    def _read_optional_date(self, value: object, source: JobSourceName) -> date | None:
        scalar = read_optional_scalar(value, "date_posted", source)
        if scalar is None:
            return None
        if isinstance(scalar, datetime):
            return scalar.date()
        if isinstance(scalar, date):
            return scalar
        if isinstance(scalar, str):
            try:
                return date.fromisoformat(scalar)
            except ValueError as error:
                raise InvalidJobPostingError(
                    source, "Invalid source posting date."
                ) from error
        raise InvalidJobPostingError(source, "Invalid source posting date.")

    def _read_optional_remote(
        self, value: object, source: JobSourceName
    ) -> bool | None:
        scalar = read_optional_scalar(value, "is_remote", source)
        if scalar is None:
            return None
        if isinstance(scalar, bool):
            return scalar
        raise InvalidJobPostingError(
            source, "Remote status must be boolean or missing."
        )
