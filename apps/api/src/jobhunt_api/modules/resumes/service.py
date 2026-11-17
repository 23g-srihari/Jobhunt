"""Local markdown resume storage repository and filesystem synchronizer."""

from datetime import UTC, datetime
from pathlib import Path

from ..collection.storage.database import get_connection
from .contracts import ResumeDetail, ResumeListResponse, ResumeSummary


class ResumeStorageManager:
    """Manages local markdown resumes on disk and in SQLite."""

    def __init__(self, db_path: Path, storage_dir: Path) -> None:
        self._db_path = db_path
        self._storage_dir = storage_dir
        self._storage_dir.mkdir(parents=True, exist_ok=True)

    @property
    def storage_dir(self) -> Path:
        return self._storage_dir

    def get_resume(self, slot: int) -> ResumeDetail | None:
        """Fetch a resume by slot, or None if unassigned."""
        self._validate_slot(slot)
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT slot, custom_name, file_name, raw_markdown, char_count, "
                "created_at, updated_at FROM resumes WHERE slot = ?",
                (slot,),
            ).fetchone()
            if not row:
                return None
            return ResumeDetail(
                slot=row["slot"],
                custom_name=row["custom_name"],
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
                "SELECT slot, custom_name, file_name, raw_markdown, char_count, "
                "created_at, updated_at FROM resumes ORDER BY slot ASC"
            ).fetchall()
            return [
                ResumeDetail(
                    slot=row["slot"],
                    custom_name=row["custom_name"],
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
                "SELECT slot, custom_name, file_name, char_count, "
                "created_at, updated_at FROM resumes ORDER BY slot ASC"
            ).fetchall()

            summaries = [
                ResumeSummary(
                    slot=row["slot"],
                    custom_name=row["custom_name"],
                    file_name=row["file_name"],
                    char_count=row["char_count"],
                    created_at=row["created_at"],
                    updated_at=row["updated_at"],
                )
                for row in rows
            ]
            count = len(summaries)
            return ResumeListResponse(
                total_resumes=count,
                can_start_collection=count >= 1,
                resumes=summaries,
            )

    def save_resume(
        self, slot: int, custom_name: str, raw_markdown: str
    ) -> ResumeDetail:
        """Save or overwrite a resume in a specific slot (1-4)."""
        self._validate_slot(slot)
        clean_name = custom_name.strip()
        clean_md = raw_markdown.strip()
        now_iso = datetime.now(UTC).isoformat()
        file_name = f"resume_{slot}.md"
        target_file = self._storage_dir / file_name

        # 1. Write to local filesystem
        target_file.write_text(clean_md, encoding="utf-8")

        # 2. Upsert into SQLite
        with get_connection(self._db_path) as conn:
            existing = conn.execute(
                "SELECT created_at FROM resumes WHERE slot = ?", (slot,)
            ).fetchone()
            created_at = existing["created_at"] if existing else now_iso

            conn.execute(
                """
                INSERT INTO resumes (
                    slot, custom_name, file_name, raw_markdown,
                    char_count, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(slot) DO UPDATE SET
                    custom_name = excluded.custom_name,
                    file_name = excluded.file_name,
                    raw_markdown = excluded.raw_markdown,
                    char_count = excluded.char_count,
                    updated_at = excluded.updated_at
                """,
                (
                    slot,
                    clean_name,
                    file_name,
                    clean_md,
                    len(clean_md),
                    created_at,
                    now_iso,
                ),
            )
            conn.commit()

        return ResumeDetail(
            slot=slot,
            custom_name=clean_name,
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

        return rowcount > 0

    def has_any_resumes(self) -> bool:
        """Readiness guard: checks if at least 1 resume is configured."""
        with get_connection(self._db_path) as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM resumes").fetchone()
            return bool(row and row["cnt"] > 0)

    @staticmethod
    def _validate_slot(slot: int) -> None:
        if slot < 1 or slot > 4:
            raise ValueError(f"Slot must be between 1 and 4, got {slot}.")
