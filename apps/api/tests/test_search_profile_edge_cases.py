"""Comprehensive edge case tests for search profiles."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from jobhunt_api.modules.collection.contracts import (
    SearchKeywords,
    SearchProfile,
)
from jobhunt_api.modules.collection.search_profile.service import SearchProfileService

# ============================================================================
# SearchKeywords Edge Cases
# ============================================================================


class TestSearchKeywordsEdgeCases:
    """Exhaustive keyword normalization and validation."""

    def test_single_keyword_no_comma(self) -> None:
        keywords = SearchKeywords(keywords="Python")
        assert keywords.keywords == "Python"

    def test_leading_trailing_spaces_removed(self) -> None:
        keywords = SearchKeywords(keywords="  Python  ")
        assert keywords.keywords == "Python"

    def test_commas_are_only_separators(self) -> None:
        """Spaces, tabs, newlines are NOT separators - only commas."""
        keywords = SearchKeywords(keywords="Python    Backend    Django")
        assert keywords.keywords == "Python    Backend    Django"

    def test_tabs_not_treated_as_whitespace_separator(self) -> None:
        """Tabs are NOT separators - only commas split terms."""
        keywords = SearchKeywords(keywords="Python\tBackend\tDjango")
        assert keywords.keywords == "Python\tBackend\tDjango"

    def test_newlines_not_treated_as_whitespace_separator(self) -> None:
        """Newlines are NOT separators - only commas split terms."""
        keywords = SearchKeywords(keywords="Python\nBackend\nDjango")
        assert keywords.keywords == "Python\nBackend\nDjango"

    def test_mixed_whitespace_not_separators(self) -> None:
        """Mixed whitespace without commas is NOT split."""
        keywords = SearchKeywords(keywords="Python  \t  Backend\n  Django")
        assert keywords.keywords == "Python  \t  Backend\n  Django"

    def test_only_commas_are_separators(self) -> None:
        """Semicolons and pipes should be treated as part of terms."""
        keywords = SearchKeywords(keywords="Python; Backend | Django")
        assert keywords.keywords == "Python; Backend | Django"

    def test_consecutive_commas_create_empty_terms_removed(self) -> None:
        keywords = SearchKeywords(keywords="Python,,Backend")
        assert keywords.keywords == "Python, Backend"

    def test_trailing_comma_ignored(self) -> None:
        keywords = SearchKeywords(keywords="Python, Backend,")
        assert keywords.keywords == "Python, Backend"

    def test_leading_comma_ignored(self) -> None:
        keywords = SearchKeywords(keywords=",Python, Backend")
        assert keywords.keywords == "Python, Backend"

    def test_only_spaces_after_split_removed(self) -> None:
        keywords = SearchKeywords(keywords="Python,   ,Backend")
        assert keywords.keywords == "Python, Backend"

    def test_very_long_keyword_phrase(self) -> None:
        long_phrase = "Senior Python Backend Developer with 10 years experience"
        keywords = SearchKeywords(keywords=long_phrase)
        assert keywords.keywords == long_phrase

    def test_special_characters_in_keywords_preserved(self) -> None:
        keywords = SearchKeywords(keywords="C++, C#, .NET")
        assert keywords.keywords == "C++, C#, .NET"

    def test_numbers_in_keywords(self) -> None:
        keywords = SearchKeywords(keywords="Python3, Django4, AWS")
        assert keywords.keywords == "Python3, Django4, AWS"

    def test_hyphenated_keywords(self) -> None:
        keywords = SearchKeywords(keywords="Full-Stack, Back-End")
        assert keywords.keywords == "Full-Stack, Back-End"

    def test_unicode_keywords(self) -> None:
        keywords = SearchKeywords(keywords="Python, ডেভেলপার, 开发")
        assert keywords.keywords == "Python, ডেভেলপার, 开发"

    def test_only_commas_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchKeywords(keywords=",,,")

    def test_only_spaces_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchKeywords(keywords="     ")

    def test_empty_string_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchKeywords(keywords="")

    def test_case_preserved(self) -> None:
        keywords = SearchKeywords(keywords="PyThOn, bAcKeNd")
        assert keywords.keywords == "PyThOn, bAcKeNd"


# ============================================================================
# SearchProfile Edge Cases
# ============================================================================


class TestSearchProfileEdgeCases:
    """Exhaustive profile creation and validation."""

    def test_minimum_valid_profile(self) -> None:
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        assert profile.profile_id is not None
        assert profile.active is True
        assert profile.country_code == "india"

    def test_maximum_keyword_groups(self) -> None:
        """Test with many keyword groups."""
        keywords_list = tuple(
            SearchKeywords(keywords=f"Keyword{i}") for i in range(100)
        )
        profile = SearchProfile(
            name="Many Keywords",
            keywords_list=keywords_list,
            location="Bengaluru",
        )
        assert len(profile.keywords_list) == 100

    def test_very_long_name(self) -> None:
        long_name = "A" * 500
        profile = SearchProfile(
            name=long_name,
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        assert profile.name == long_name

    def test_very_long_location(self) -> None:
        long_location = "San Francisco, California, United States" * 10
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location=long_location,
        )
        assert profile.location == long_location

    def test_country_code_case_insensitive(self) -> None:
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            country_code="INDIA",
        )
        assert profile.country_code == "india"

    def test_country_code_with_spaces_stripped(self) -> None:
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            country_code="  india  ",
        )
        assert profile.country_code == "india"

    def test_active_flag_true(self) -> None:
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            active=True,
        )
        assert profile.active is True

    def test_active_flag_false(self) -> None:
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            active=False,
        )
        assert profile.active is False

    def test_created_at_preserved_and_normalized(self) -> None:
        original_time = datetime(2026, 11, 13, 18, 30, tzinfo=UTC)
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            created_at=original_time,
        )
        assert profile.created_at == original_time

    def test_created_at_with_different_timezone_normalized(self) -> None:
        """Ensure non-UTC timezones are converted to UTC."""
        import datetime as dt

        tz_offset = dt.timezone(dt.timedelta(hours=5, minutes=30))
        time_in_tz = datetime(2026, 11, 13, 23, 30, tzinfo=tz_offset)
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            created_at=time_in_tz,
        )
        assert profile.created_at.tzinfo == UTC
        assert profile.created_at.hour == 18  # 23:30 +05:30 = 18:00 UTC

    def test_name_with_leading_trailing_spaces_stripped(self) -> None:
        profile = SearchProfile(
            name="  Test Profile  ",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        assert profile.name == "Test Profile"

    def test_location_with_leading_trailing_spaces_stripped(self) -> None:
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="  Bengaluru  ",
        )
        assert profile.location == "Bengaluru"

    def test_special_characters_in_name(self) -> None:
        profile = SearchProfile(
            name="Python & Backend @ 2026 #Job",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        assert profile.name == "Python & Backend @ 2026 #Job"

    def test_special_characters_in_location(self) -> None:
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="New York, NY 10001, USA (Remote Optional)",
        )
        assert profile.location == "New York, NY 10001, USA (Remote Optional)"

    def test_generated_profile_ids_are_unique(self) -> None:
        profiles = [
            SearchProfile(
                name=f"Profile {i}",
                keywords_list=(SearchKeywords(keywords="Python"),),
                location="Bengaluru",
            )
            for i in range(100)
        ]
        ids = [p.profile_id for p in profiles]
        assert len(ids) == len(set(ids))  # All unique

    def test_explicit_profile_id_preserved(self) -> None:
        explicit_id = uuid4()
        profile = SearchProfile(
            profile_id=explicit_id,
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        assert profile.profile_id == explicit_id

    def test_updated_at_defaults_to_now(self) -> None:
        before = datetime.now(UTC)
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        after = datetime.now(UTC)
        assert before <= profile.updated_at <= after

    def test_created_at_defaults_to_now(self) -> None:
        before = datetime.now(UTC)
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        after = datetime.now(UTC)
        assert before <= profile.created_at <= after

    def test_empty_name_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchProfile(
                name="",
                keywords_list=(SearchKeywords(keywords="Python"),),
                location="Bengaluru",
            )

    def test_whitespace_only_name_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchProfile(
                name="   ",
                keywords_list=(SearchKeywords(keywords="Python"),),
                location="Bengaluru",
            )

    def test_empty_location_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchProfile(
                name="Test",
                keywords_list=(SearchKeywords(keywords="Python"),),
                location="",
            )

    def test_whitespace_only_location_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchProfile(
                name="Test",
                keywords_list=(SearchKeywords(keywords="Python"),),
                location="   ",
            )

    def test_empty_keywords_list_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchProfile(
                name="Test",
                keywords_list=(),
                location="Bengaluru",
            )

    def test_naive_created_at_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchProfile(
                name="Test",
                keywords_list=(SearchKeywords(keywords="Python"),),
                location="Bengaluru",
                created_at=datetime(2026, 11, 13, 18, 0),  # No timezone
            )

    def test_naive_updated_at_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SearchProfile(
                name="Test",
                keywords_list=(SearchKeywords(keywords="Python"),),
                location="Bengaluru",
                updated_at=datetime(2026, 11, 13, 18, 0),  # No timezone
            )


# ============================================================================
# SearchProfileService Edge Cases
# ============================================================================


class TestSearchProfileServiceEdgeCases:
    """Exhaustive service operation edge cases."""

    def test_create_and_immediately_retrieve(self) -> None:
        service = SearchProfileService()
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        response = service.create_profile(profile)
        retrieved = service.get_profile(profile.profile_id)
        assert response.profile_id == retrieved.profile_id

    def test_retrieve_nonexistent_profile_raises_keyerror(self) -> None:
        service = SearchProfileService()
        with pytest.raises(KeyError):
            service.get_profile(uuid4())

    def test_list_empty_service(self) -> None:
        service = SearchProfileService()
        assert service.list_profiles() == ()

    def test_list_all_profiles_active_and_inactive(self) -> None:
        service = SearchProfileService()
        active = SearchProfile(
            name="Active",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            active=True,
        )
        inactive = SearchProfile(
            name="Inactive",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            active=False,
        )
        service.create_profile(active)
        service.create_profile(inactive)
        all_profiles = service.list_profiles(active_only=False)
        active_only = service.list_profiles(active_only=True)
        assert len(all_profiles) == 2
        assert len(active_only) == 1

    def test_update_preserves_profile_id(self) -> None:
        service = SearchProfileService()
        original = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        service.create_profile(original)
        updated = SearchProfile(
            profile_id=original.profile_id,
            name="Updated",
            keywords_list=(SearchKeywords(keywords="Django"),),
            location="Hyderabad",
            created_at=original.created_at,
        )
        result = service.update_profile(original.profile_id, updated)
        assert result.profile_id == original.profile_id

    def test_update_nonexistent_profile_raises_keyerror(self) -> None:
        service = SearchProfileService()
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        with pytest.raises(KeyError):
            service.update_profile(uuid4(), profile)

    def test_update_with_mismatched_id_raises_valueerror(self) -> None:
        service = SearchProfileService()
        original = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        service.create_profile(original)
        mismatched = SearchProfile(
            profile_id=uuid4(),  # Different ID
            name="Updated",
            keywords_list=(SearchKeywords(keywords="Django"),),
            location="Hyderabad",
            created_at=original.created_at,
        )
        with pytest.raises(ValueError, match="does not match"):
            service.update_profile(original.profile_id, mismatched)

    def test_delete_profile_and_cannot_retrieve(self) -> None:
        service = SearchProfileService()
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        service.create_profile(profile)
        service.delete_profile(profile.profile_id)
        with pytest.raises(KeyError):
            service.get_profile(profile.profile_id)

    def test_delete_nonexistent_profile_raises_keyerror(self) -> None:
        service = SearchProfileService()
        with pytest.raises(KeyError):
            service.delete_profile(uuid4())

    def test_create_duplicate_profile_id_raises_valueerror(self) -> None:
        service = SearchProfileService()
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        service.create_profile(profile)
        with pytest.raises(ValueError, match="already exists"):
            service.create_profile(profile)

    def test_multiple_sequential_creates(self) -> None:
        service = SearchProfileService()
        profiles = [
            SearchProfile(
                name=f"Profile {i}",
                keywords_list=(SearchKeywords(keywords=f"Tech{i}"),),
                location="Bengaluru",
            )
            for i in range(10)
        ]
        for profile in profiles:
            service.create_profile(profile)
        all_profiles = service.list_profiles(active_only=False)
        assert len(all_profiles) == 10

    def test_multiple_sequential_updates(self) -> None:
        service = SearchProfileService()
        profile = SearchProfile(
            name="Original",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        service.create_profile(profile)
        for i in range(10):
            updated = SearchProfile(
                profile_id=profile.profile_id,
                name=f"Updated {i}",
                keywords_list=(SearchKeywords(keywords=f"Tech{i}"),),
                location="Bengaluru",
                created_at=profile.created_at,
            )
            result = service.update_profile(profile.profile_id, updated)
            assert result.name == f"Updated {i}"

    def test_list_order_consistent(self) -> None:
        service = SearchProfileService()
        profiles = [
            SearchProfile(
                name=f"Profile {i}",
                keywords_list=(SearchKeywords(keywords="Python"),),
                location="Bengaluru",
            )
            for i in range(5)
        ]
        for profile in profiles:
            service.create_profile(profile)
        first_list = service.list_profiles(active_only=False)
        second_list = service.list_profiles(active_only=False)
        assert [p.profile_id for p in first_list] == [p.profile_id for p in second_list]

    def test_activate_deactivate_profile(self) -> None:
        service = SearchProfileService()
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            active=False,
        )
        service.create_profile(profile)
        active_list = service.list_profiles(active_only=True)
        assert len(active_list) == 0

        activated = SearchProfile(
            profile_id=profile.profile_id,
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            active=True,
            created_at=profile.created_at,
        )
        service.update_profile(profile.profile_id, activated)
        active_list = service.list_profiles(active_only=True)
        assert len(active_list) == 1

    def test_update_created_at_not_overwritten(self) -> None:
        """Ensure created_at is not inadvertently changed."""
        service = SearchProfileService()
        original_created = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
            created_at=original_created,
        )
        service.create_profile(profile)
        updated = SearchProfile(
            profile_id=profile.profile_id,
            name="Updated",
            keywords_list=(SearchKeywords(keywords="Django"),),
            location="Hyderabad",
            created_at=original_created,
        )
        result = service.update_profile(profile.profile_id, updated)
        assert result.created_at == original_created

    def test_updated_at_changes_on_update(self) -> None:
        """Ensure updated_at is set to current time on update."""
        service = SearchProfileService()
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python"),),
            location="Bengaluru",
        )
        created = service.create_profile(profile)

        # Wait a tiny bit to ensure time difference
        import time

        time.sleep(0.01)

        updated_profile = SearchProfile(
            profile_id=profile.profile_id,
            name="Updated",
            keywords_list=(SearchKeywords(keywords="Django"),),
            location="Hyderabad",
            created_at=profile.created_at,
        )
        updated = service.update_profile(profile.profile_id, updated_profile)
        assert updated.updated_at >= created.updated_at


# ============================================================================
# Response Conversion Edge Cases
# ============================================================================


class TestResponseConversionEdgeCases:
    """Test conversion from profile to response."""

    def test_response_contains_all_fields(self) -> None:
        profile = SearchProfile(
            name="Test",
            keywords_list=(SearchKeywords(keywords="Python, Django"),),
            location="Bengaluru",
            country_code="usa",
            active=False,
        )
        response = SearchProfileService._to_response(profile)
        assert response.profile_id == profile.profile_id
        assert response.name == profile.name
        assert response.keywords_list == profile.keywords_list
        assert response.location == profile.location
        assert response.country_code == profile.country_code
        assert response.active == profile.active
        assert response.created_at == profile.created_at
        assert response.updated_at == profile.updated_at

    def test_response_preserves_multiple_keyword_groups(self) -> None:
        keywords = (
            SearchKeywords(keywords="Python, Backend"),
            SearchKeywords(keywords="Django, FastAPI"),
            SearchKeywords(keywords="AWS, Docker"),
        )
        profile = SearchProfile(
            name="Complex",
            keywords_list=keywords,
            location="Bengaluru",
        )
        response = SearchProfileService._to_response(profile)
        assert len(response.keywords_list) == 3
        assert response.keywords_list[0].keywords == "Python, Backend"
        assert response.keywords_list[1].keywords == "Django, FastAPI"
        assert response.keywords_list[2].keywords == "AWS, Docker"
