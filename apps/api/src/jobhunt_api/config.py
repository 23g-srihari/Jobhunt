"""Centralized application configuration and domain settings."""

import os

from pydantic import BaseModel, ConfigDict, Field


class Settings(BaseModel):
    """Runtime configuration loaded from environment with safe defaults."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    api_title: str = Field(
        default_factory=lambda: os.getenv("JOBHUNT_API_TITLE", "JobHunt API")
    )
    api_version: str = Field(
        default_factory=lambda: os.getenv("JOBHUNT_API_VERSION", "0.1.0")
    )

    default_results_per_search: int = Field(
        default_factory=lambda: int(
            os.getenv("JOBHUNT_DEFAULT_RESULTS_PER_SEARCH", "20")
        )
    )
    bootstrap_window_days: int = Field(
        default_factory=lambda: int(os.getenv("JOBHUNT_BOOTSTRAP_WINDOW_DAYS", "15"))
    )
    incremental_overlap_minutes: int = Field(
        default_factory=lambda: int(
            os.getenv("JOBHUNT_INCREMENTAL_OVERLAP_MINUTES", "120")
        )
    )

    min_lookback_hours: int = 1
    max_lookback_hours: int = 744  # 31 days
    seconds_per_hour: int = 3600
    seconds_per_minute: int = 60
    hours_per_day: int = 24


settings = Settings()
