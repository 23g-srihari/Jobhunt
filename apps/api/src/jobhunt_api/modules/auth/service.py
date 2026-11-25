"""SQLite-backed authentication service for 4-digit master PIN."""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime
from pathlib import Path

from ..collection.storage.database import get_connection

ITERATIONS = 100_000


class AuthService:
    """Manages master PIN hashing, storage, and constant-time verification."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def _hash_pin(self, pin: str, salt: str) -> str:
        """Derive key via PBKDF2-HMAC-SHA256."""
        derived = hashlib.pbkdf2_hmac(
            "sha256",
            pin.encode("utf-8"),
            salt.encode("utf-8"),
            ITERATIONS,
        )
        return derived.hex()

    def is_pin_configured(self) -> bool:
        """Return True if a master PIN exists in database."""
        with get_connection(self._db_path) as conn:
            row = conn.execute("SELECT id FROM app_security WHERE id = 1").fetchone()
            return bool(row)

    def setup_pin(self, pin: str) -> bool:
        """Configure master PIN if not previously set."""
        if self.is_pin_configured():
            return False

        salt = secrets.token_hex(16)
        pin_hash = self._hash_pin(pin, salt)
        now_iso = datetime.now(UTC).isoformat()

        with get_connection(self._db_path) as conn:
            conn.execute(
                "INSERT INTO app_security "
                "(id, pin_hash, pin_salt, created_at, updated_at) "
                "VALUES (1, ?, ?, ?, ?)",
                (pin_hash, salt, now_iso, now_iso),
            )
            conn.commit()
        return True

    def verify_pin(self, pin: str) -> bool:
        """Verify entered PIN against stored PBKDF2 hash using constant time."""
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT pin_hash, pin_salt FROM app_security WHERE id = 1"
            ).fetchone()

            if not row:
                return False

            stored_hash = row["pin_hash"]
            salt = row["pin_salt"]
            computed_hash = self._hash_pin(pin, salt)
            return hmac.compare_digest(stored_hash, computed_hash)

    def reset_pin(self, current_pin: str, new_pin: str) -> bool:
        """Update master PIN if current PIN passes verification."""
        if not self.verify_pin(current_pin):
            return False

        new_salt = secrets.token_hex(16)
        new_hash = self._hash_pin(new_pin, new_salt)
        now_iso = datetime.now(UTC).isoformat()

        with get_connection(self._db_path) as conn:
            conn.execute(
                "UPDATE app_security SET pin_hash = ?, pin_salt = ?, updated_at = ? "
                "WHERE id = 1",
                (new_hash, new_salt, now_iso),
            )
            conn.commit()
        return True
