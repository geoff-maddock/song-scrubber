"""Standalone entrypoint for the frozen desktop build.

Boots the FastAPI app with a programmatic uvicorn server (no --reload, no
watchfiles) and prints a readiness marker on stdout so the Electron main
process can learn the chosen port. This file is NOT used by the normal
`uvicorn backend.main:app --reload` dev workflow — that path never imports it,
so dev behavior is unchanged.

Run directly for a production-style boot:  python sidecar.py
Honors env: SS_HOST (default 127.0.0.1), SS_PORT (default: a free port),
SS_DATA_DIR (writable data dir; see config._default_data_root).
"""
from __future__ import annotations

import os
import socket
import sys
from pathlib import Path

READY_MARKER = "SONG_SCRUBBER_READY"


def _free_port() -> int:
    """Grab an OS-assigned free loopback port. There's a tiny window between
    releasing it here and uvicorn binding it; the Electron side closes that by
    polling /api/health rather than trusting the port blindly."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def main() -> None:
    # When frozen, make sure the bundled package root is importable.
    if getattr(sys, "frozen", False):
        sys.path.insert(0, str(Path(sys._MEIPASS)))  # type: ignore[attr-defined]

    host = os.environ.get("SS_HOST", "127.0.0.1")
    _env_port = (os.environ.get("SS_PORT") or "").strip()
    port = int(_env_port) if _env_port and _env_port != "0" else _free_port()

    import uvicorn
    from backend.main import app

    # Authoritative readiness/port channel for the Electron supervisor, printed
    # before uvicorn.run() blocks. Electron also polls /api/health to confirm
    # the server is actually serving (not just that we picked a port).
    print(f"{READY_MARKER} host={host} port={port}", flush=True)

    uvicorn.run(app, host=host, port=port, reload=False, workers=1, log_level="info")


if __name__ == "__main__":
    main()
