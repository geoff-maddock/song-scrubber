"""Per-upload session management backed by temp directories."""
from __future__ import annotations

import json
import secrets
import time
from pathlib import Path

import config


class Session:
    def __init__(self, session_id: str):
        self.id = session_id
        self.dir = config.TMP_DIR / session_id
        self.dir.mkdir(parents=True, exist_ok=True)

    # --- file paths ---
    @property
    def source_path(self) -> Path:
        return self.dir / "source.mp3"

    @property
    def wav_path(self) -> Path:
        return self.dir / "audio16k.wav"

    @property
    def export_path(self) -> Path:
        return self.dir / "censored.mp3"

    @property
    def meta_path(self) -> Path:
        return self.dir / "meta.json"

    # --- cached transcript / metadata ---
    def save_meta(self, data: dict) -> None:
        self.meta_path.write_text(json.dumps(data), encoding="utf-8")

    def load_meta(self) -> dict | None:
        if self.meta_path.exists():
            return json.loads(self.meta_path.read_text(encoding="utf-8"))
        return None


def new_session() -> Session:
    return Session(secrets.token_urlsafe(9))


def get_session(session_id: str) -> Session | None:
    safe = secrets.compare_digest  # discourage path tricks
    if "/" in session_id or "\\" in session_id or ".." in session_id:
        return None
    path = config.TMP_DIR / session_id
    if path.is_dir():
        return Session(session_id)
    return None


def cleanup_old(max_age_hours: float = 24) -> int:
    """Delete session dirs older than max_age_hours. Returns count removed."""
    import shutil

    cutoff = time.time() - max_age_hours * 3600
    removed = 0
    for child in config.TMP_DIR.iterdir():
        if child.is_dir() and child.stat().st_mtime < cutoff:
            shutil.rmtree(child, ignore_errors=True)
            removed += 1
    return removed
