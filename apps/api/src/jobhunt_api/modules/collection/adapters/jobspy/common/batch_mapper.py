"""Map a JobSpy DataFrame while isolating invalid rows from valid siblings."""

from collections.abc import Mapping
from datetime import datetime

import pandas as pd

from ....contracts import (
    CollectionError,
    CollectionErrorCategory,
    DiscoveredJobPosting,
    InvalidJobPostingError,
    JobSourceName,
)
from .job_posting_mapper import JobSpyJobPostingMapper


class JobSpyBatchMapper:
    """Translate one result batch into valid postings and row-level failures."""

    def __init__(self, posting_mapper: JobSpyJobPostingMapper) -> None:
        self._posting_mapper = posting_mapper

    def map_batch(
        self,
        frame: pd.DataFrame,
        *,
        source: JobSourceName,
        collected_at: datetime,
    ) -> tuple[tuple[DiscoveredJobPosting, ...], tuple[CollectionError, ...]]:
        """Return valid jobs/errors without discarding the batch for one bad row."""

        postings: list[DiscoveredJobPosting] = []
        errors: list[CollectionError] = []
        for provider_record in frame.to_dict(orient="records"):
            try:
                postings.append(
                    self._posting_mapper.map_job_posting(
                        provider_record,
                        source=source,
                        collected_at=collected_at,
                    )
                )
            except InvalidJobPostingError, TypeError, ValueError:
                errors.append(self._invalid_record_error(provider_record))
        return tuple(postings), tuple(errors)

    @staticmethod
    def _invalid_record_error(
        provider_record: Mapping[str, object],
    ) -> CollectionError:
        raw_listing_id = provider_record.get("id")
        source_listing_id = (
            raw_listing_id.strip()
            if isinstance(raw_listing_id, str) and raw_listing_id.strip()
            else None
        )
        return CollectionError(
            category=CollectionErrorCategory.INVALID_RESPONSE,
            message="A JobSpy job record failed normalization.",
            source_listing_id=source_listing_id,
        )
