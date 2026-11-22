"""Local markdown resume storage repository and filesystem synchronizer."""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from ..collection.storage.database import get_connection
from .contracts import ResumeDetail, ResumeListResponse, ResumeSummary


class ResumeStorageManager:
    """Manages local markdown resumes on disk and in SQLite."""

    def __init__(
        self,
        db_path: Path,
        storage_dir: Path,
        log_emitter: Callable[[str, str], None] | None = None,
    ) -> None:
        self._db_path = db_path
        self._storage_dir = storage_dir
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        self._log_emitter = log_emitter

    @property
    def storage_dir(self) -> Path:
        return self._storage_dir

    def get_resume(self, slot: int) -> ResumeDetail | None:
        """Fetch a resume by slot, or None if unassigned."""
        self._validate_slot(slot)
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT slot, custom_name, years_of_experience, file_name, "
                "raw_markdown, char_count, created_at, updated_at "
                "FROM resumes WHERE slot = ?",
                (slot,),
            ).fetchone()
            if not row:
                return None
            return ResumeDetail(
                slot=row["slot"],
                custom_name=row["custom_name"],
                years_of_experience=float(row["years_of_experience"]),
                file_name=row["file_name"],
                raw_markdown=row["raw_markdown"],
                char_count=row["char_count"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )

    def get_all_resumes(self) -> list[ResumeDetail]:
        """Fetch all configured resumes with full markdown content."""
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                "SELECT slot, custom_name, years_of_experience, file_name, "
                "raw_markdown, char_count, created_at, updated_at "
                "FROM resumes ORDER BY slot ASC"
            ).fetchall()
            return [
                ResumeDetail(
                    slot=row["slot"],
                    custom_name=row["custom_name"],
                    years_of_experience=float(row["years_of_experience"]),
                    file_name=row["file_name"],
                    raw_markdown=row["raw_markdown"],
                    char_count=row["char_count"],
                    created_at=row["created_at"],
                    updated_at=row["updated_at"],
                )
                for row in rows
            ]

    def list_resumes(self) -> ResumeListResponse:
        """List all configured resumes sorted by slot."""
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                "SELECT slot, custom_name, years_of_experience, file_name, "
                "char_count, created_at, updated_at "
                "FROM resumes ORDER BY slot ASC"
            ).fetchall()

            summaries = [
                ResumeSummary(
                    slot=row["slot"],
                    custom_name=row["custom_name"],
                    years_of_experience=float(row["years_of_experience"]),
                    file_name=row["file_name"],
                    char_count=row["char_count"],
                    created_at=row["created_at"],
                    updated_at=row["updated_at"],
                )
                for row in rows
            ]
            count = len(summaries)
            can_start = count >= 1 and all(
                s.years_of_experience is not None and s.years_of_experience >= 0.0
                for s in summaries
            )
            return ResumeListResponse(
                total_resumes=count,
                can_start_collection=can_start,
                resumes=summaries,
            )

    def save_resume(
        self,
        slot: int,
        custom_name: str,
        raw_markdown: str,
        years_of_experience: float = 0.0,
    ) -> ResumeDetail:
        """Save or overwrite a resume in a specific slot (1-4)."""
        self._validate_slot(slot)
        valid_yoe = self._validate_experience(years_of_experience)
        clean_name = custom_name.strip()
        clean_md = raw_markdown.strip()
        now_iso = datetime.now(UTC).isoformat()
        file_name = f"resume_{slot}.md"
        target_file = self._storage_dir / file_name

        target_file.write_text(clean_md, encoding="utf-8")

        with get_connection(self._db_path) as conn:
            existing = conn.execute(
                "SELECT created_at FROM resumes WHERE slot = ?", (slot,)
            ).fetchone()
            created_at = existing["created_at"] if existing else now_iso

            conn.execute(
                """
                INSERT INTO resumes (
                    slot, custom_name, years_of_experience, file_name,
                    raw_markdown, char_count, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(slot) DO UPDATE SET
                    custom_name = excluded.custom_name,
                    years_of_experience = excluded.years_of_experience,
                    file_name = excluded.file_name,
                    raw_markdown = excluded.raw_markdown,
                    char_count = excluded.char_count,
                    updated_at = excluded.updated_at
                """,
                (
                    slot,
                    clean_name,
                    valid_yoe,
                    file_name,
                    clean_md,
                    len(clean_md),
                    created_at,
                    now_iso,
                ),
            )
            conn.commit()

        if self._log_emitter is not None:
            self._log_emitter(
                "INFO",
                f"Saved resume slot {slot}: '{clean_name}' "
                f"({valid_yoe} yrs, {len(clean_md)} chars)",
            )

        return ResumeDetail(
            slot=slot,
            custom_name=clean_name,
            years_of_experience=valid_yoe,
            file_name=file_name,
            raw_markdown=clean_md,
            char_count=len(clean_md),
            created_at=created_at,
            updated_at=now_iso,
        )

    def delete_resume(self, slot: int) -> bool:
        """Remove a resume from SQLite and disk."""
        self._validate_slot(slot)
        file_name = f"resume_{slot}.md"
        target_file = self._storage_dir / file_name

        with get_connection(self._db_path) as conn:
            cursor = conn.execute("DELETE FROM resumes WHERE slot = ?", (slot,))
            conn.commit()
            rowcount = cursor.rowcount

        if target_file.exists():
            target_file.unlink(missing_ok=True)

        if rowcount > 0 and self._log_emitter is not None:
            self._log_emitter("INFO", f"Deleted resume from slot {slot}.")

        return rowcount > 0

    def has_any_resumes(self) -> bool:
        """Readiness guard: checks if at least 1 resume is configured."""
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM resumes WHERE years_of_experience >= 0.0"
            ).fetchone()
            return bool(row and row["cnt"] > 0)

    @staticmethod
    def _validate_slot(slot: int) -> None:
        if slot < 1 or slot > 4:
            raise ValueError(f"Slot must be between 1 and 4, got {slot}.")

    @staticmethod
    def _validate_experience(years: float) -> float:
        if years < 0.0 or years > 50.0:
            raise ValueError(
                f"years_of_experience must be between 0.0 and 50.0, got {years}."
            )
        return round(float(years), 2)
