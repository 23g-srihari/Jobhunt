"""Search profile management with optional SQLite persistence."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from ..contracts import (
    SearchKeywords,
    SearchProfile,
    SearchProfileResponse,
    SearchProfileUpdate,
)
from ..storage.database import get_connection, init_database

MAX_SEARCH_PROFILES = 5


class ProfileLimitExceededError(Exception):
    """Raised when creating a profile would exceed the maximum card cap."""


class SearchProfileService:
    """Manage user-defined search profiles backed by SQLite or memory."""

    def __init__(
        self,
        db_path: Path | None = None,
        *,
        max_profiles: int | None = None,
    ) -> None:
        self._db_path = Path(db_path) if db_path is not None else None
        self._max_profiles = max_profiles
        self._profiles: dict[UUID, SearchProfile] = {}
        if self._db_path is not None:
            init_database(self._db_path)

    def create_profile(self, profile: SearchProfile) -> SearchProfileResponse:
        """Persist a new search profile and return its public response."""
        if (
            self._max_profiles is not None
            and len(self.list_profiles(active_only=False)) >= self._max_profiles
        ):
            raise ProfileLimitExceededError(
                f"Maximum {self._max_profiles} target roles & locations allowed."
            )

        if self._db_path is None:
            if profile.profile_id in self._profiles:
                raise ValueError(f"Profile {profile.profile_id} already exists.")
            self._profiles[profile.profile_id] = profile
            return self._to_response(profile)

        keywords_json = json.dumps(
            [{"keywords": item.keywords} for item in profile.keywords_list]
        )
        try:
            with get_connection(self._db_path) as conn:
                conn.execute(
                    """
                    INSERT INTO search_profiles (
                        profile_id, name, keywords_json, location,
                        country_code, active, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        str(profile.profile_id),
                        profile.name,
                        keywords_json,
                        profile.location,
                        profile.country_code,
                        1 if profile.active else 0,
                        profile.created_at.isoformat(),
                        profile.updated_at.isoformat(),
                    ),
                )
                conn.commit()
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Profile {profile.profile_id} already exists.") from exc
        return self._to_response(profile)

    def get_profile(self, profile_id: UUID) -> SearchProfileResponse:
        """Retrieve a single search profile by UUID."""
        if self._db_path is None:
            profile = self._profiles.get(profile_id)
            if profile is None:
                raise KeyError(f"Profile {profile_id} not found.")
            return self._to_response(profile)

        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """
                SELECT profile_id, name, keywords_json, location,
                       country_code, active, created_at, updated_at
                FROM search_profiles WHERE profile_id = ?;
                """,
                (str(profile_id),),
            ).fetchone()
        if row is None:
            raise KeyError(f"Profile {profile_id} not found.")
        return self._to_response(self._row_to_profile(row))

    def list_profiles(
        self, active_only: bool = True
    ) -> tuple[SearchProfileResponse, ...]:
        """List stored search profiles, optionally filtering to active ones."""
        if self._db_path is None:
            profiles = list(self._profiles.values())
            if active_only:
                profiles = [p for p in profiles if p.active]
            return tuple(self._to_response(p) for p in profiles)

        query = """
            SELECT profile_id, name, keywords_json, location,
                   country_code, active, created_at, updated_at
            FROM search_profiles
        """
        if active_only:
            query += " WHERE active = 1"
        query += " ORDER BY created_at ASC;"
        with get_connection(self._db_path) as conn:
            rows = conn.execute(query).fetchall()
        return tuple(self._to_response(self._row_to_profile(r)) for r in rows)

    def update_profile(
        self, profile_id: UUID, update: SearchProfileUpdate
    ) -> SearchProfileResponse:
        """Replace the editable settings of an existing profile."""
        if self._db_path is None:
            stored = self._profiles.get(profile_id)
            if stored is None:
                raise KeyError(f"Profile {profile_id} not found.")
            replaced = self._merge_update(stored, update)
            self._profiles[profile_id] = replaced
            return self._to_response(replaced)

        existing = self.get_profile(profile_id)
        updated_at = datetime.now(UTC)
        keywords_json = json.dumps(
            [{"keywords": item.keywords} for item in update.keywords_list]
        )
        with get_connection(self._db_path) as conn:
            conn.execute(
                """
                UPDATE search_profiles
                SET name = ?, keywords_json = ?, location = ?,
                    country_code = ?, active = ?, updated_at = ?
                WHERE profile_id = ?;
                """,
                (
                    update.name,
                    keywords_json,
                    update.location,
                    update.country_code,
                    1 if update.active else 0,
                    updated_at.isoformat(),
                    str(profile_id),
                ),
            )
            conn.commit()
        return SearchProfileResponse(
            profile_id=existing.profile_id,
            name=update.name,
            keywords_list=update.keywords_list,
            location=update.location,
            country_code=update.country_code,
            active=update.active,
            created_at=existing.created_at,
            updated_at=updated_at,
        )

    def delete_profile(self, profile_id: UUID) -> None:
        """Delete a search profile by UUID."""
        if self._db_path is None:
            if profile_id not in self._profiles:
                raise KeyError(f"Profile {profile_id} not found.")
            del self._profiles[profile_id]
            return

        with get_connection(self._db_path) as conn:
            cursor = conn.execute(
                "DELETE FROM search_profiles WHERE profile_id = ?;",
                (str(profile_id),),
            )
            conn.commit()
        if cursor.rowcount == 0:
            raise KeyError(f"Profile {profile_id} not found.")

    @staticmethod
    def _merge_update(
        stored: SearchProfile, update: SearchProfileUpdate
    ) -> SearchProfile:
        return SearchProfile(
            profile_id=stored.profile_id,
            name=update.name,
            keywords_list=update.keywords_list,
            location=update.location,
            country_code=update.country_code,
            active=update.active,
            created_at=stored.created_at,
            updated_at=datetime.now(UTC),
        )

    @staticmethod
    def _row_to_profile(row: sqlite3.Row) -> SearchProfile:
        raw_keywords = json.loads(str(row["keywords_json"]))
        keywords = tuple(
            SearchKeywords(keywords=str(item["keywords"])) for item in raw_keywords
        )
        return SearchProfile(
            profile_id=UUID(str(row["profile_id"])),
            name=str(row["name"]),
            keywords_list=keywords,
            location=str(row["location"]),
            country_code=str(row["country_code"]),
            active=bool(row["active"]),
            created_at=datetime.fromisoformat(str(row["created_at"])),
            updated_at=datetime.fromisoformat(str(row["updated_at"])),
        )

    @staticmethod
    def _to_response(profile: SearchProfile) -> SearchProfileResponse:
        return SearchProfileResponse(
            profile_id=profile.profile_id,
            name=profile.name,
            keywords_list=profile.keywords_list,
            location=profile.location,
            country_code=profile.country_code,
            active=profile.active,
            created_at=profile.created_at,
            updated_at=profile.updated_at,
        )
