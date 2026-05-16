"""Single-instance lockfile.

On startup, check for a recorded PID; if it's still alive, exit. Otherwise
atomically claim the lock and register release via atexit. Stale lockfiles
from a prior crash are reaped automatically.
"""
import atexit
import os
import sys

from config import LOCKFILE_PATH


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _read_pid(path: str) -> int | None:
    try:
        with open(path, "r") as f:
            text = f.read().strip()
    except FileNotFoundError:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _try_create(path: str) -> bool:
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        return False
    try:
        os.write(fd, str(os.getpid()).encode())
    finally:
        os.close(fd)
    return True


def acquire() -> None:
    """Claim the lock or exit(1) if another live instance is running."""
    for _ in range(2):
        if _try_create(LOCKFILE_PATH):
            atexit.register(release)
            return
        existing_pid = _read_pid(LOCKFILE_PATH)
        if existing_pid is not None and _pid_alive(existing_pid):
            sys.stderr.write(
                f"[v2] Another instance is already running (PID {existing_pid}). Exiting.\n"
            )
            sys.exit(1)
        try:
            os.unlink(LOCKFILE_PATH)
        except FileNotFoundError:
            pass
    sys.stderr.write("[v2] Could not acquire lockfile after retry. Exiting.\n")
    sys.exit(1)


def release() -> None:
    """Delete the lockfile if it still belongs to us."""
    pid = _read_pid(LOCKFILE_PATH)
    if pid == os.getpid():
        try:
            os.unlink(LOCKFILE_PATH)
        except FileNotFoundError:
            pass
