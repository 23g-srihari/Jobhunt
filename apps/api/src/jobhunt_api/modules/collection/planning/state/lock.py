"""Single instance process lock to prevent concurrent scraper execution."""

import os
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path


class ProcessAlreadyRunningError(RuntimeError):
    """Raised when another instance of the scraper is actively running."""


@contextmanager
def acquire_process_lock(lock_file: Path | str) -> Iterator[None]:
    """Acquire a cooperative process lock, raising if another PID holds it."""
    path = Path(lock_file).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        try:
            pid = int(path.read_text(encoding="utf-8").strip())
            if pid != os.getpid() and _is_pid_alive(pid):
                raise ProcessAlreadyRunningError(
                    f"Process already running with PID {pid}"
                )
            if pid == os.getpid():
                raise ProcessAlreadyRunningError(
                    f"Process already running with PID {pid}"
                )
        except ValueError:
            pass
    path.write_text(str(os.getpid()), encoding="utf-8")
    try:
        yield
    finally:
        if path.exists():
            with suppress(OSError):
                path.unlink()


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False
