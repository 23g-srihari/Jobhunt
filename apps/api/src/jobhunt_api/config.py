"""Centralized application configuration and domain settings."""

import os
import sys
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


def resolve_data_dir() -> Path:
    """Resolve the writable runtime directory for database, resumes, and settings."""
    configured = os.getenv("JOBHUNT_DATA_DIR", "").strip()
    if configured:
        return Path(configured).expanduser()
    if getattr(sys, "frozen", False):
        if os.name == "nt":
            local_app_data = os.getenv("LOCALAPPDATA", "").strip()
            base = (
                Path(local_app_data)
                if local_app_data
                else Path.home() / "AppData" / "Local"
            )
            return base / "JobHunt"
        xdg_data = os.getenv("XDG_DATA_HOME", "").strip()
        base = Path(xdg_data) if xdg_data else Path.home() / ".local" / "share"
        return base / "JobHunt"
    return Path("data")


def resolve_db_path(data_dir: Path | None = None) -> Path:
    """Resolve the primary SQLite database file path inside the data directory."""
    root = data_dir if data_dir is not None else resolve_data_dir()
    return root / "jobhunt.db"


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
