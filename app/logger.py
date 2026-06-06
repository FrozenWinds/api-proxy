"""Async-safe JSONL logger with file rotation.

Uses asyncio.Lock to serialize writes from concurrent coroutines, ensuring
each JSON line is written atomically. File rotation renames the active log
when it exceeds the configured size threshold.
"""

import asyncio
import json
import os
from pathlib import Path
from typing import Optional

from app.config import settings


class JsonlLogger:
    """Coroutine-safe JSONL logger with automatic file rotation."""

    def __init__(
        self,
        log_dir: str,
        max_mb: int = 100,
        max_backups: int = 5,
    ):
        self.log_dir = Path(log_dir)
        self.log_path = self.log_dir / "proxy.jsonl"
        self.max_bytes = max_mb * 1024 * 1024
        self.max_backups = max_backups
        self._lock = asyncio.Lock()
        self._file: Optional[Path] = None

    # ── Lifecycle ──────────────────────────────────────────────

    def start(self) -> None:
        """Create the log directory and file if they don't exist."""
        self.log_dir.mkdir(parents=True, exist_ok=True)
        # Touch the file so it exists for readers
        self.log_path.touch(exist_ok=True)

    def stop(self) -> None:
        """No-op: file handles are opened/closed per-write for simplicity."""
        pass

    # ── Write ──────────────────────────────────────────────────

    async def write(self, entry: dict) -> None:
        """Append one JSON line to the log file (thread-safe via lock)."""
        async with self._lock:
            line = json.dumps(entry, ensure_ascii=False, default=str) + "\n"
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line)
                f.flush()
                size = f.tell()
            if size > self.max_bytes:
                self._rotate()

    # ── Read ───────────────────────────────────────────────────

    def read_all(self, limit: int = 0, offset: int = 0) -> list[dict]:
        """Read entries from the active log file, newest first.

        Args:
            limit: Max entries to return (0 = all).
            offset: Skip this many of the newest entries.

        Returns:
            List of log entry dicts ordered newest-first.
        """
        entries: list[dict] = []
        if not self.log_path.exists():
            return entries

        with open(self.log_path, "r", encoding="utf-8") as f:
            for line in f:
                stripped = line.strip()
                if stripped:
                    try:
                        entries.append(json.loads(stripped))
                    except json.JSONDecodeError:
                        continue  # skip corrupted lines

        # Newest first
        entries.reverse()

        if offset:
            entries = entries[offset:]
        if limit:
            entries = entries[:limit]
        return entries

    def get_by_id(self, entry_id: str) -> Optional[dict]:
        """Find a single log entry by its UUID.

        Searches the active file first, then rotated files (most recent first).
        Returns None if not found.
        """
        # Check active file
        found = self._search_file(self.log_path, entry_id)
        if found:
            return found

        # Check rotated files (most recent first)
        for i in range(1, self.max_backups + 1):
            p = self.log_path.with_suffix(f".jsonl.{i}")
            if p.exists():
                found = self._search_file(p, entry_id)
                if found:
                    return found
        return None

    @staticmethod
    def _search_file(path: Path, entry_id: str) -> Optional[dict]:
        """Linear scan a JSONL file for a specific entry ID."""
        if not path.exists():
            return None
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                stripped = line.strip()
                if stripped:
                    try:
                        entry = json.loads(stripped)
                        if entry.get("id") == entry_id:
                            return entry
                    except json.JSONDecodeError:
                        continue
        return None

    # ── Rotation ───────────────────────────────────────────────

    def _rotate(self) -> None:
        """Rotate the log file: shift .1 → .2, .2 → .3, etc., then
        rename current → .1 and start a fresh file."""
        # Remove the oldest backup if it exists
        oldest = self.log_path.with_suffix(f".jsonl.{self.max_backups}")
        if oldest.exists():
            oldest.unlink()

        # Shift backups: N-1 → N, ..., 1 → 2
        for i in range(self.max_backups - 1, 0, -1):
            src = self.log_path.with_suffix(f".jsonl.{i}")
            dst = self.log_path.with_suffix(f".jsonl.{i + 1}")
            if src.exists():
                src.rename(dst)

        # Rename current file -> .1
        backup = self.log_path.with_suffix(".jsonl.1")
        self.log_path.rename(backup)

        # Start new file
        self.log_path.touch(exist_ok=True)


# Module-level singleton
logger = JsonlLogger(
    log_dir=settings.log_dir,
    max_mb=settings.log_max_mb,
    max_backups=settings.log_max_backups,
)