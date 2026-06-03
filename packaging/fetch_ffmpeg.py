"""Fetch pinned ffmpeg + ffprobe binaries for bundling into the desktop build.

Downloads the current OS/arch pair into packaging/ffmpeg/ where the PyInstaller
spec picks them up and places them at <bundle>/ffmpeg/. The frozen runtime hook
(rthook_frozen_env.py) then points config at them, so the app never needs a
system ffmpeg. pydub needs BOTH ffmpeg and ffprobe.

Run on each build OS (CI does this per-runner):  python packaging/fetch_ffmpeg.py

Sources / licensing (flagged as an open question for the user):
  • linux64 / win64: BtbN FFmpeg-Builds, **LGPL** variant (no --enable-gpl).
  • macOS: evermeet.cx (x86_64) / OSXExperts (arm64). NOTE: confirm license
    terms before shipping — wired here for CI but pending sign-off.
"""
from __future__ import annotations

import io
import os
import platform
import stat
import sys
import tarfile
import urllib.request
import zipfile
import zipfile as _zip
from pathlib import Path

OUT = Path(__file__).resolve().parent / "ffmpeg"

# Rolling "latest" BtbN tag. TODO(pin): replace with a dated autobuild tag for
# reproducible builds once the user signs off on a version.
_BTBN = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest"

# Each entry: (url, archive_kind, members{tool: path-suffix-in-archive})
SOURCES = {
    ("Linux", "x86_64"): (
        f"{_BTBN}/ffmpeg-master-latest-linux64-lgpl.tar.xz", "tar",
        {"ffmpeg": "/bin/ffmpeg", "ffprobe": "/bin/ffprobe"},
    ),
    ("Windows", "AMD64"): (
        f"{_BTBN}/ffmpeg-master-latest-win64-lgpl.zip", "zip",
        {"ffmpeg.exe": "/bin/ffmpeg.exe", "ffprobe.exe": "/bin/ffprobe.exe"},
    ),
    # macOS: evermeet ships ffmpeg/ffprobe as separate zips (x86_64). Apple
    # Silicon uses OSXExperts. Confirm licensing before release.
    ("Darwin", "x86_64"): (
        "https://evermeet.cx/ffmpeg/getrelease/zip", "zip-each",
        {"ffmpeg": "https://evermeet.cx/ffmpeg/getrelease/ffmpeg/zip",
         "ffprobe": "https://evermeet.cx/ffmpeg/getrelease/ffprobe/zip"},
    ),
    ("Darwin", "arm64"): (
        "https://www.osxexperts.net", "manual",
        {},  # filled in once an arm64 source is settled (open question)
    ),
}


def _get(url: str) -> bytes:
    print(f"  downloading {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "song-scrubber-build"})
    with urllib.request.urlopen(req, timeout=300) as r:  # noqa: S310 (trusted hosts)
        return r.read()


def _make_exec(p: Path) -> None:
    p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def main() -> int:
    key = (platform.system(), platform.machine())
    if key not in SOURCES:
        print(f"No ffmpeg source configured for {key}", file=sys.stderr)
        return 2
    url, kind, members = SOURCES[key]
    if kind == "manual" or not members:
        print(f"ffmpeg for {key} must be provided manually (see SOURCES note).", file=sys.stderr)
        return 3

    OUT.mkdir(parents=True, exist_ok=True)

    if kind == "tar":
        data = _get(url)
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as tf:
            for tool, suffix in members.items():
                member = next(m for m in tf.getmembers() if m.name.endswith(suffix))
                with tf.extractfile(member) as src:
                    (OUT / tool).write_bytes(src.read())
                _make_exec(OUT / tool)
                print(f"  -> {OUT / tool}")
    elif kind == "zip":
        data = _get(url)
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for tool, suffix in members.items():
                name = next(n for n in zf.namelist() if n.endswith(suffix))
                (OUT / tool).write_bytes(zf.read(name))
                print(f"  -> {OUT / tool}")
    elif kind == "zip-each":
        for tool, tool_url in members.items():
            with _zip.ZipFile(io.BytesIO(_get(tool_url))) as zf:
                name = next(n for n in zf.namelist() if Path(n).name == tool)
                (OUT / tool).write_bytes(zf.read(name))
            _make_exec(OUT / tool)
            print(f"  -> {OUT / tool}")

    print(f"ffmpeg/ffprobe ready in {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
