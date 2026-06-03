"""Central logging: write to a rotating file in the data dir AND to stderr.

The frozen desktop app has no visible console, so the file log (in
config.LOG_DIR) is the primary way to debug. The log path is stable and shown
by the /api/logs endpoint and the Electron error dialog.
"""
from __future__ import annotations

import logging
import logging.handlers
import sys

import config

LOG_FILE = config.LOG_DIR / "song-scrubber.log"
_CONFIGURED = False


def setup_logging(level: int = logging.INFO) -> str:
    """Idempotently configure root + uvicorn loggers. Returns the log path."""
    global _CONFIGURED
    if _CONFIGURED:
        return str(LOG_FILE)

    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    file_h = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_h.setFormatter(fmt)
    stream_h = logging.StreamHandler(sys.stderr)
    stream_h.setFormatter(fmt)

    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(file_h)
    root.addHandler(stream_h)

    # Route uvicorn/fastapi access+error logs through the same handlers.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "faster_whisper"):
        lg = logging.getLogger(name)
        lg.handlers = []
        lg.propagate = True

    _CONFIGURED = True
    logging.getLogger("song_scrubber").info("Logging to %s", LOG_FILE)
    return str(LOG_FILE)


def tail(lines: int = 200) -> str:
    try:
        with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-lines:])
    except FileNotFoundError:
        return "(no log file yet)"
