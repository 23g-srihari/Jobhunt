"""SQLite storage layer for raw jobs, live logs, and resume embeddings."""

from .database import get_connection, init_database
from .repository import JobHuntRepository

__all__ = [
    "JobHuntRepository",
    "get_connection",
    "init_database",
]
