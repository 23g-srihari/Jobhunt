"""Deterministic content fingerprints for already-identified job postings."""

import hashlib
import json

from ..contracts import DiscoveredJobPosting
from .models import CONTENT_FINGERPRINT_VERSION

_HASH_ALGORITHM = "sha256"
_JSON_ENCODING = "utf-8"


def calculate_job_content_hash(job: DiscoveredJobPosting) -> str:
    """Fingerprint source content, excluding collection time and job identity."""

    canonical_content = {
        "fingerprint_version": CONTENT_FINGERPRINT_VERSION,
        "role": _canonical_short_text(job.role),
        "company": _canonical_short_text(job.company),
        "location": _canonical_short_text(job.location),
        "job_link": str(job.job_link),
        "direct_job_link": str(job.direct_job_link) if job.direct_job_link else None,
        "date_posted": job.date_posted.isoformat() if job.date_posted else None,
        "description": canonical_description(job.description),
        "is_remote": job.is_remote,
    }
    serialized_content = json.dumps(
        canonical_content,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.new(_HASH_ALGORITHM)
    digest.update(serialized_content.encode(_JSON_ENCODING))
    return digest.hexdigest()


def calculate_metadata_hash(job: DiscoveredJobPosting) -> str:
    """Fingerprint metadata without description for incomplete observations."""

    return calculate_job_content_hash(job.model_copy(update={"description": None}))


def canonical_description(description: str | None) -> str | None:
    """Normalize line endings and outer whitespace, preserving Markdown indentation."""

    if description is None:
        return None
    normalized_description = "\n".join(description.splitlines()).strip()
    return normalized_description or None


def _canonical_short_text(value: str | None) -> str | None:
    """Trim short metadata fields without ignoring meaningful case differences."""

    if value is None:
        return None
    normalized_text = " ".join(value.splitlines()).strip()
    return normalized_text or None
