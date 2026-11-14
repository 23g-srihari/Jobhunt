"""In-memory search profile management for local testing and API development."""

from uuid import UUID

from ..contracts import SearchProfile, SearchProfileResponse


class SearchProfileService:
    """Manage user-defined search profiles without persistence yet."""

    def __init__(self) -> None:
        self._profiles: dict[UUID, SearchProfile] = {}

    def create_profile(self, profile: SearchProfile) -> SearchProfileResponse:
        """Store a new search profile and return its response representation."""

        if profile.profile_id in self._profiles:
            raise ValueError(f"Profile {profile.profile_id} already exists.")
        self._profiles[profile.profile_id] = profile
        return self._to_response(profile)

    def get_profile(self, profile_id: UUID) -> SearchProfileResponse:
        """Retrieve a single profile by ID."""

        profile = self._profiles.get(profile_id)
        if profile is None:
            raise KeyError(f"Profile {profile_id} not found.")
        return self._to_response(profile)

    def list_profiles(
        self, active_only: bool = True
    ) -> tuple[SearchProfileResponse, ...]:
        """List all profiles, optionally filtering to active ones only."""

        profiles = list(self._profiles.values())
        if active_only:
            profiles = [p for p in profiles if p.active]
        return tuple(self._to_response(p) for p in profiles)

    def update_profile(
        self, profile_id: UUID, updated_profile: SearchProfile
    ) -> SearchProfileResponse:
        """Replace an existing profile with new values."""

        if profile_id not in self._profiles:
            raise KeyError(f"Profile {profile_id} not found.")
        if updated_profile.profile_id != profile_id:
            raise ValueError("Profile ID in payload does not match URL parameter.")
        self._profiles[profile_id] = updated_profile
        return self._to_response(updated_profile)

    def delete_profile(self, profile_id: UUID) -> None:
        """Remove a profile by ID."""

        if profile_id not in self._profiles:
            raise KeyError(f"Profile {profile_id} not found.")
        del self._profiles[profile_id]

    @staticmethod
    def _to_response(profile: SearchProfile) -> SearchProfileResponse:
        """Convert a stored profile to its API response representation."""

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
