"""In-memory search profile management for local testing and API development."""

from datetime import UTC, datetime
from uuid import UUID

from ..contracts import SearchProfile, SearchProfileResponse, SearchProfileUpdate


class SearchProfileService:
    """Manage user-defined search profiles in memory."""

    def __init__(self) -> None:
        self._profiles: dict[UUID, SearchProfile] = {}

    def create_profile(self, profile: SearchProfile) -> SearchProfileResponse:
        if profile.profile_id in self._profiles:
            raise ValueError(f"Profile {profile.profile_id} already exists.")
        self._profiles[profile.profile_id] = profile
        return self._to_response(profile)

    def get_profile(self, profile_id: UUID) -> SearchProfileResponse:
        profile = self._profiles.get(profile_id)
        if profile is None:
            raise KeyError(f"Profile {profile_id} not found.")
        return self._to_response(profile)

    def list_profiles(
        self, active_only: bool = True
    ) -> tuple[SearchProfileResponse, ...]:
        profiles = list(self._profiles.values())
        if active_only:
            profiles = [p for p in profiles if p.active]
        return tuple(self._to_response(p) for p in profiles)

    def update_profile(
        self, profile_id: UUID, update: SearchProfileUpdate
    ) -> SearchProfileResponse:
        """Replace the editable settings of an existing profile."""
        stored = self._profiles.get(profile_id)
        if stored is None:
            raise KeyError(f"Profile {profile_id} not found.")
        replaced = SearchProfile(
            profile_id=stored.profile_id,
            name=update.name,
            keywords_list=update.keywords_list,
            location=update.location,
            country_code=update.country_code,
            active=update.active,
            created_at=stored.created_at,
            updated_at=datetime.now(UTC),
        )
        self._profiles[profile_id] = replaced
        return self._to_response(replaced)

    def delete_profile(self, profile_id: UUID) -> None:
        if profile_id not in self._profiles:
            raise KeyError(f"Profile {profile_id} not found.")
        del self._profiles[profile_id]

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
