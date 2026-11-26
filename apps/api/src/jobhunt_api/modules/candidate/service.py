"""SQLite persistence service for candidate profile management."""

import json
from datetime import UTC, datetime
from pathlib import Path

from ..collection.storage.database import get_connection
from .contracts import (
    CandidateProfile,
    CandidateProfileUpdate,
    EducationItem,
    ExperienceItem,
)


class CandidateProfileService:
    """Manages candidate profile persistence in SQLite."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get_profile(self) -> CandidateProfile:
        """Fetch candidate profile or return empty default if unset."""
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT full_name, avatar_url, experiences_json, education_json, "
                "created_at, updated_at FROM user_profile WHERE id = 1"
            ).fetchone()

            if not row:
                return CandidateProfile()

            exp_raw = json.loads(row["experiences_json"] or "[]")
            edu_raw = json.loads(row["education_json"] or "[]")

            return CandidateProfile(
                full_name=row["full_name"],
                avatar_url=row["avatar_url"],
                experiences=[ExperienceItem(**item) for item in exp_raw],
                education=[EducationItem(**item) for item in edu_raw],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )

    def save_profile(self, update: CandidateProfileUpdate) -> CandidateProfile:
        """Atomically upsert candidate profile in SQLite."""
        now_iso = datetime.now(UTC).isoformat()
        exp_json = json.dumps([item.model_dump() for item in update.experiences])
        edu_json = json.dumps([item.model_dump() for item in update.education])

        with get_connection(self._db_path) as conn:
            existing = conn.execute(
                "SELECT created_at FROM user_profile WHERE id = 1"
            ).fetchone()
            created_at = existing["created_at"] if existing else now_iso

            conn.execute(
                """
                INSERT INTO user_profile (
                    id, full_name, avatar_url, experiences_json, education_json,
                    created_at, updated_at
                )
                VALUES (1, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    full_name = excluded.full_name,
                    avatar_url = excluded.avatar_url,
                    experiences_json = excluded.experiences_json,
                    education_json = excluded.education_json,
                    updated_at = excluded.updated_at
                """,
                (
                    update.full_name,
                    update.avatar_url,
                    exp_json,
                    edu_json,
                    created_at,
                    now_iso,
                ),
            )
            conn.commit()

        return CandidateProfile(
            full_name=update.full_name,
            avatar_url=update.avatar_url,
            experiences=update.experiences,
            education=update.education,
            created_at=created_at,
            updated_at=now_iso,
        )
